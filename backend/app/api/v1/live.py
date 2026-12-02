"""
Gemini Live API WebSocket proxy endpoint.

Handles real-time bidirectional audio/video sessions:
- Client connects via WebSocket
- Backend proxies frames to Gemini Live API
- Returns audio response and text transcript back to client

Protocol (client → server JSON messages):
  { "type": "setup", "agent_id": 1, "session_id": "optional" }
  { "type": "audio", "data": "<base64 PCM16 audio chunk>" }
  { "type": "video_frame", "data": "<base64 JPEG frame>" }
  { "type": "text", "message": "user typed text" }
  { "type": "end_session" }

Protocol (server → client JSON messages):
  { "type": "setup_complete", "supports_audio": true }
  { "type": "audio", "data": "<base64 PCM16 audio response>" }
  { "type": "transcript", "text": "...", "role": "user|model" }
  { "type": "error", "message": "..." }
  { "type": "session_ended" }
"""
import json
import logging
import asyncio
import base64
from typing import Optional
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Depends, Query
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.models.agent import Agent
from app.models.provider import Provider, ProviderCredential
from app.core.security import decrypt_credential
from app.core.config import settings
from app.core.secrets import get_secret

logger = logging.getLogger("agent_studio.live")

router = APIRouter()

GEMINI_LIVE_URL = "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"


def _get_gemini_api_key(db: Session) -> Optional[str]:
    """Resolve Gemini API key from live .env, DB credentials, or Secret Manager."""
    from app.core.config import get_env_api_key
    from app.services.llm.factory import resolve_provider_api_key

    provider = db.query(Provider).filter(Provider.name == "gemini").first()
    if provider:
        key = resolve_provider_api_key(provider, db)
        if key:
            return key
    env_key = get_env_api_key("GEMINI_API_KEY")
    if env_key:
        return env_key
    secret_key = get_secret("GEMINI_API_KEY")
    if secret_key and secret_key.strip():
        return secret_key.strip()
    return None


@router.websocket("/live")
async def live_session(
    websocket: WebSocket,
    agent_id: Optional[int] = Query(None, description="Agent ID for system instructions"),
    db: Session = Depends(get_db),
):
    """
    WebSocket endpoint proxying client ↔ Gemini Live API.
    Supports audio streaming and video frame analysis.
    """
    await websocket.accept()

    # Resolve Gemini API key
    api_key = _get_gemini_api_key(db)
    if not api_key:
        await websocket.send_text(json.dumps({
            "type": "error",
            "message": "Gemini API key is not configured. Please set up the Gemini provider in Admin → Providers."
        }))
        await websocket.close()
        return

    # Resolve agent system instructions
    system_instructions = "You are a helpful AI assistant. Respond naturally in conversation."
    agent_name = "Assistant"
    if agent_id:
        agent = db.query(Agent).filter(Agent.id == agent_id).first()
        if agent:
            agent_name = agent.name
            parts = [f"You are {agent.name}."]
            if agent.description:
                parts.append(agent.description.strip())
            parts.append(agent.system_instructions or "Answer helpfully and accurately.")
            system_instructions = "\n\n".join(parts)

    # Connect to Gemini Live API
    try:
        import websockets as ws_lib
        gemini_url = f"{GEMINI_LIVE_URL}?key={api_key}"

        async with ws_lib.connect(
            gemini_url,
            additional_headers={"Content-Type": "application/json"},
            ping_interval=20,
            ping_timeout=10,
        ) as gemini_ws:

            # Send initial BidiGenerateContent setup message
            setup_msg = {
                "setup": {
                    "model": "models/gemini-2.0-flash-exp",
                    "generation_config": {
                        "response_modalities": ["AUDIO", "TEXT"],
                        "speech_config": {
                            "voice_config": {
                                "prebuilt_voice_config": {
                                    "voice_name": "Aoede"
                                }
                            }
                        }
                    },
                    "system_instruction": {
                        "parts": [{"text": system_instructions}]
                    }
                }
            }
            await gemini_ws.send(json.dumps(setup_msg))

            # Notify client setup is complete
            await websocket.send_text(json.dumps({
                "type": "setup_complete",
                "supports_audio": True,
                "agent_name": agent_name
            }))

            async def forward_client_to_gemini():
                """Read from client WebSocket and forward to Gemini Live."""
                try:
                    async for raw in websocket.iter_text():
                        try:
                            msg = json.loads(raw)
                        except Exception:
                            continue

                        msg_type = msg.get("type")

                        if msg_type == "audio":
                            # PCM16 audio chunk from client microphone
                            audio_data = msg.get("data", "")
                            if audio_data:
                                await gemini_ws.send(json.dumps({
                                    "realtime_input": {
                                        "media_chunks": [{
                                            "mime_type": "audio/pcm;rate=16000",
                                            "data": audio_data
                                        }]
                                    }
                                }))

                        elif msg_type == "video_frame":
                            # JPEG video frame from client camera
                            frame_data = msg.get("data", "")
                            if frame_data:
                                await gemini_ws.send(json.dumps({
                                    "realtime_input": {
                                        "media_chunks": [{
                                            "mime_type": "image/jpeg",
                                            "data": frame_data
                                        }]
                                    }
                                }))

                        elif msg_type == "text":
                            # User typed a text message during live session
                            text_msg = msg.get("message", "")
                            if text_msg:
                                await gemini_ws.send(json.dumps({
                                    "client_content": {
                                        "turns": [{
                                            "role": "user",
                                            "parts": [{"text": text_msg}]
                                        }],
                                        "turn_complete": True
                                    }
                                }))

                        elif msg_type == "end_session":
                            await gemini_ws.close()
                            break

                except (WebSocketDisconnect, Exception) as e:
                    logger.info(f"Client disconnected from live session: {e}")
                    try:
                        await gemini_ws.close()
                    except Exception:
                        pass

            async def forward_gemini_to_client():
                """Read from Gemini Live and forward to client WebSocket."""
                try:
                    async for raw_response in gemini_ws:
                        try:
                            resp = json.loads(raw_response)
                        except Exception:
                            continue

                        # Handle server content (text + audio)
                        server_content = resp.get("serverContent", {})
                        if server_content:
                            model_turn = server_content.get("modelTurn", {})
                            parts = model_turn.get("parts", [])
                            for part in parts:
                                # Text transcript
                                if "text" in part and part["text"]:
                                    await websocket.send_text(json.dumps({
                                        "type": "transcript",
                                        "text": part["text"],
                                        "role": "model"
                                    }))

                                # Audio response (PCM16)
                                if "inlineData" in part:
                                    inline = part["inlineData"]
                                    if inline.get("mimeType", "").startswith("audio/"):
                                        await websocket.send_text(json.dumps({
                                            "type": "audio",
                                            "data": inline.get("data", ""),
                                            "mime_type": inline.get("mimeType", "audio/pcm;rate=24000")
                                        }))

                        # Handle user input transcription
                        input_transcription = resp.get("inputTranscription", {})
                        if input_transcription.get("text"):
                            await websocket.send_text(json.dumps({
                                "type": "transcript",
                                "text": input_transcription["text"],
                                "role": "user"
                            }))

                        # Handle errors from Gemini
                        if resp.get("error"):
                            err = resp["error"]
                            await websocket.send_text(json.dumps({
                                "type": "error",
                                "message": err.get("message", "Gemini Live error")
                            }))

                except Exception as e:
                    logger.warning(f"Gemini Live stream ended: {e}")
                    try:
                        await websocket.send_text(json.dumps({
                            "type": "session_ended",
                            "message": "Live session ended."
                        }))
                    except Exception:
                        pass

            # Run both directions concurrently
            await asyncio.gather(
                forward_client_to_gemini(),
                forward_gemini_to_client(),
                return_exceptions=True
            )

    except Exception as e:
        logger.error(f"Failed to connect to Gemini Live API: {e}")
        try:
            await websocket.send_text(json.dumps({
                "type": "error",
                "message": f"Failed to start live session: {str(e)}"
            }))
            await websocket.close()
        except Exception:
            pass
