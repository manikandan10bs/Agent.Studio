/**
 * LiveVideoChat – Real-time camera + audio session via Gemini Live API.
 *
 * Architecture:
 * - getUserMedia() for camera + microphone
 * - AudioWorklet captures raw PCM16 audio → WebSocket to backend
 * - requestAnimationFrame → canvas → JPEG → WebSocket (video frames ~1fps)
 * - Backend proxies everything to Gemini Live API
 * - Receives text transcripts + audio responses back
 * - AudioContext plays back audio responses
 */
import React, { useState, useRef, useCallback, useEffect } from 'react';
import { Video, VideoOff, Mic, MicOff, X, Loader2, AlertCircle, Radio } from 'lucide-react';
import { getWsBase } from '../../services/api';
import { LiveMessage } from '../../types';

interface LiveVideoChatProps {
  agentId: number;
  agentName: string;
  onTranscript: (text: string, role: 'user' | 'model') => void;
  onClose: () => void;
}

export const LiveVideoChat: React.FC<LiveVideoChatProps> = ({
  agentId,
  agentName,
  onTranscript,
  onClose,
}) => {
  const [status, setStatus] = useState<'idle' | 'connecting' | 'active' | 'error'>('idle');
  const [errorMsg, setErrorMsg] = useState('');
  const [isMuted, setIsMuted] = useState(false);
  const [isCameraOn, setIsCameraOn] = useState(true);

  const videoRef = useRef<HTMLVideoElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const audioContextRef = useRef<AudioContext | null>(null);
  const frameIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const audioWorkletRef = useRef<AudioWorkletNode | null>(null);

  const stopAll = useCallback(() => {
    // Stop video frame capture
    if (frameIntervalRef.current) {
      clearInterval(frameIntervalRef.current);
      frameIntervalRef.current = null;
    }
    // Stop audio worklet
    if (audioWorkletRef.current) {
      audioWorkletRef.current.disconnect();
      audioWorkletRef.current = null;
    }
    // Stop media tracks
    if (streamRef.current) {
      streamRef.current.getTracks().forEach(t => t.stop());
      streamRef.current = null;
    }
    // Close audio context
    if (audioContextRef.current) {
      audioContextRef.current.close().catch(() => {});
      audioContextRef.current = null;
    }
    // Close WebSocket
    if (wsRef.current) {
      wsRef.current.close();
      wsRef.current = null;
    }
    setStatus('idle');
  }, []);

  const startSession = useCallback(async () => {
    setStatus('connecting');
    setErrorMsg('');

    try {
      // 1. Request camera + mic permissions
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { width: 640, height: 480, facingMode: 'user' },
        audio: true,
      });
      streamRef.current = stream;

      // 2. Attach video preview
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        videoRef.current.muted = true;
        await videoRef.current.play().catch(() => {});
      }

      // 3. Connect to backend WebSocket
      const wsBase = getWsBase();
      const wsUrl = `${wsBase}/live?agent_id=${agentId}`;
      const ws = new WebSocket(wsUrl);
      wsRef.current = ws;

      ws.onopen = () => {
        // Session setup handled by backend automatically
      };

      ws.onmessage = async (evt) => {
        try {
          const msg: LiveMessage = JSON.parse(evt.data);

          if (msg.type === 'setup_complete') {
            setStatus('active');
            startVideoCapture();
            startAudioCapture(stream);
          } else if (msg.type === 'transcript') {
            onTranscript(msg.text || '', msg.role || 'model');
          } else if (msg.type === 'audio' && msg.data) {
            // Play audio response
            playAudioResponse(msg.data, msg.mime_type);
          } else if (msg.type === 'error') {
            setErrorMsg(msg.message || 'Live session error');
            setStatus('error');
            stopAll();
          } else if (msg.type === 'session_ended') {
            stopAll();
          }
        } catch {
          // ignore malformed messages
        }
      };

      ws.onerror = () => {
        setErrorMsg('WebSocket connection failed. Check your network and Gemini API key.');
        setStatus('error');
        stopAll();
      };

      ws.onclose = () => {
        if (status === 'active') stopAll();
      };

    } catch (err: any) {
      if (err.name === 'NotAllowedError' || err.name === 'PermissionDeniedError') {
        setErrorMsg('Camera/microphone permission denied. Please allow access in your browser.');
      } else {
        setErrorMsg(err.message || 'Failed to start live session.');
      }
      setStatus('error');
      stopAll();
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agentId, onTranscript]);

  const startVideoCapture = useCallback(() => {
    if (!canvasRef.current || !videoRef.current) return;
    const canvas = canvasRef.current;
    const video = videoRef.current;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    // Capture 1 frame per second
    frameIntervalRef.current = setInterval(() => {
      if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) return;
      if (!isCameraOn) return;

      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
      canvas.toBlob(
        (blob) => {
          if (!blob) return;
          const reader = new FileReader();
          reader.onload = () => {
            const dataUrl = reader.result as string;
            const base64 = dataUrl.split(',')[1];
            if (base64 && wsRef.current?.readyState === WebSocket.OPEN) {
              wsRef.current.send(JSON.stringify({
                type: 'video_frame',
                data: base64,
              }));
            }
          };
          reader.readAsDataURL(blob);
        },
        'image/jpeg',
        0.6
      );
    }, 1000); // 1 fps — sufficient for scene understanding
  }, [isCameraOn]);

  const startAudioCapture = useCallback(async (stream: MediaStream) => {
    try {
      const ctx = new AudioContext({ sampleRate: 16000 });
      audioContextRef.current = ctx;

      const source = ctx.createMediaStreamSource(stream);

      // Simple ScriptProcessor for PCM16 (AudioWorklet requires extra setup)
      const processor = ctx.createScriptProcessor(4096, 1, 1);
      processor.onaudioprocess = (event) => {
        if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) return;
        if (isMuted) return;

        const float32 = event.inputBuffer.getChannelData(0);
        // Convert Float32 → PCM16
        const pcm16 = new Int16Array(float32.length);
        for (let i = 0; i < float32.length; i++) {
          pcm16[i] = Math.max(-32768, Math.min(32767, float32[i] * 32768));
        }

        // Base64 encode
        const uint8 = new Uint8Array(pcm16.buffer);
        let binary = '';
        uint8.forEach(b => { binary += String.fromCharCode(b); });
        const base64 = btoa(binary);

        wsRef.current.send(JSON.stringify({
          type: 'audio',
          data: base64,
        }));
      };

      source.connect(processor);
      processor.connect(ctx.destination);
      audioWorkletRef.current = processor as any;
    } catch (err) {
      console.warn('Audio capture setup failed:', err);
    }
  }, [isMuted]);

  const playAudioResponse = async (base64Data: string, _mimeType?: string) => {
    try {
      if (!audioContextRef.current) return;
      const ctx = audioContextRef.current;

      const binary = atob(base64Data);
      const bytes = new Uint8Array(binary.length);
      for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);

      const audioBuffer = await ctx.decodeAudioData(bytes.buffer.slice(0));
      const source = ctx.createBufferSource();
      source.buffer = audioBuffer;
      source.connect(ctx.destination);
      source.start(0);
    } catch {
      // Audio playback failed silently
    }
  };

  const toggleMute = () => setIsMuted(m => !m);
  const toggleCamera = () => setIsCameraOn(c => !c);

  const handleClose = () => {
    stopAll();
    onClose();
  };

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      stopAll();
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm">
      <div className="bg-slate-900 border border-slate-700 rounded-2xl w-full max-w-2xl mx-4 overflow-hidden shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between px-4 py-3 border-b border-slate-700">
          <div className="flex items-center gap-2">
            <Radio className={`w-4 h-4 ${status === 'active' ? 'text-red-400 animate-pulse' : 'text-slate-500'}`} />
            <span className="text-sm font-semibold text-slate-200">
              Live Session — {agentName}
            </span>
            {status === 'active' && (
              <span className="text-xs bg-red-500/20 text-red-400 border border-red-500/30 px-2 py-0.5 rounded-full">
                LIVE
              </span>
            )}
          </div>
          <button onClick={handleClose} className="p-1 rounded hover:bg-slate-700 text-slate-400">
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Video preview */}
        <div className="relative bg-black aspect-video">
          <video
            ref={videoRef}
            className={`w-full h-full object-cover ${!isCameraOn ? 'opacity-0' : ''}`}
            playsInline
            muted
          />
          <canvas ref={canvasRef} width={320} height={240} className="hidden" />

          {!isCameraOn && (
            <div className="absolute inset-0 flex items-center justify-center">
              <VideoOff className="w-12 h-12 text-slate-600" />
            </div>
          )}

          {status === 'connecting' && (
            <div className="absolute inset-0 flex flex-col items-center justify-center bg-black/60">
              <Loader2 className="w-8 h-8 animate-spin text-cyan-400 mb-2" />
              <span className="text-sm text-slate-300">Connecting to Gemini Live...</span>
            </div>
          )}

          {status === 'error' && (
            <div className="absolute inset-0 flex flex-col items-center justify-center bg-black/70 p-4">
              <AlertCircle className="w-8 h-8 text-red-400 mb-2" />
              <p className="text-sm text-red-300 text-center max-w-xs">{errorMsg}</p>
            </div>
          )}
        </div>

        {/* Controls */}
        <div className="flex items-center justify-between px-6 py-4 bg-slate-800/50">
          <div className="flex gap-3">
            <button
              onClick={toggleMute}
              className={`p-3 rounded-full border transition-colors ${
                isMuted
                  ? 'bg-red-500/20 border-red-500/40 text-red-400'
                  : 'bg-slate-700 border-slate-600 text-slate-300 hover:bg-slate-600'
              }`}
              title={isMuted ? 'Unmute microphone' : 'Mute microphone'}
            >
              {isMuted ? <MicOff className="w-5 h-5" /> : <Mic className="w-5 h-5" />}
            </button>

            <button
              onClick={toggleCamera}
              className={`p-3 rounded-full border transition-colors ${
                !isCameraOn
                  ? 'bg-slate-600 border-slate-500 text-slate-400'
                  : 'bg-slate-700 border-slate-600 text-slate-300 hover:bg-slate-600'
              }`}
              title={isCameraOn ? 'Turn off camera' : 'Turn on camera'}
            >
              {isCameraOn ? <Video className="w-5 h-5" /> : <VideoOff className="w-5 h-5" />}
            </button>
          </div>

          <div className="flex gap-3">
            {status === 'idle' || status === 'error' ? (
              <button
                onClick={startSession}
                className="px-5 py-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-black font-semibold text-sm transition-colors"
              >
                Start Live
              </button>
            ) : (
              <button
                onClick={stopAll}
                className="px-5 py-2 rounded-lg bg-red-500 hover:bg-red-400 text-white font-semibold text-sm transition-colors"
              >
                End Session
              </button>
            )}
          </div>
        </div>

        {/* Info bar */}
        <div className="px-4 py-2 border-t border-slate-700 bg-slate-900">
          <p className="text-xs text-slate-500 text-center">
            Camera and microphone data are processed in real-time and not stored. Powered by Gemini Live API.
          </p>
        </div>
      </div>
    </div>
  );
};

export default LiveVideoChat;
