import json
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.security import get_password_hash
from app.models.user import User, UserQuota
from app.models.provider import Provider, ProviderCredential, Model
from app.core.security import encrypt_credential, mask_api_key
from app.models.agent import Agent, AgentVersion
from app.models.knowledge import KnowledgeBase

DEFAULT_PROVIDERS = [
    {
        "name": "gemini",
        "display_name": "Google Gemini",
        "models": [
            # supports_vision=True: Gemini multimodal models accept image input
            # supports_live=True: Gemini Live API (real-time audio/video)
            {"identifier": "gemini-2.5-flash", "display_name": "Gemini 2.5 Flash", "context": 1000000, "vision": True, "live": True},
            {"identifier": "gemini-2.5-pro", "display_name": "Gemini 2.5 Pro", "context": 2000000, "vision": True, "live": False},
            {"identifier": "gemini-2.0-flash", "display_name": "Gemini 2.0 Flash", "context": 1000000, "vision": True, "live": True},
            {"identifier": "gemini-1.5-pro", "display_name": "Gemini 1.5 Pro", "context": 2000000, "vision": True, "live": False},
            {"identifier": "gemini-1.5-flash", "display_name": "Gemini 1.5 Flash", "context": 1000000, "vision": True, "live": False},
            # Keep legacy identifiers so existing agents don't break
            {"identifier": "gemini-3.8-flash", "display_name": "Gemini 3.8 Flash (Legacy)", "context": 1000000, "vision": True, "live": False},
            {"identifier": "gemini-3.8-pro", "display_name": "Gemini 3.8 Pro (Legacy)", "context": 2000000, "vision": True, "live": False},
        ]
    },
    {
        "name": "groq",
        "display_name": "GroqCloud",
        "models": [
            # Groq text-only models (no vision support in Groq's standard API)
            {"identifier": "llama-3.3-70b-versatile", "display_name": "Llama 3.3 70B Versatile", "context": 128000, "vision": False, "live": False},
            {"identifier": "llama-3.1-8b-instant", "display_name": "Llama 3.1 8B Instant", "context": 128000, "vision": False, "live": False},
            {"identifier": "mixtral-8x7b-32768", "display_name": "Mixtral 8x7B 32k", "context": 32768, "vision": False, "live": False},
            {"identifier": "openai/gpt-oss-20b", "display_name": "GPT-OSS 20B", "context": 128000, "vision": False, "live": False},
            {"identifier": "openai/gpt-oss-120b", "display_name": "GPT-OSS 120B", "context": 128000, "vision": False, "live": False},
        ]
    },
    {
        "name": "openrouter",
        "display_name": "OpenRouter",
        "models": [
            # OpenRouter routes to underlying models; vision depends on the routed model
            {"identifier": "anthropic/claude-3.5-sonnet", "display_name": "Claude 3.5 Sonnet", "context": 200000, "vision": True, "live": False},
            {"identifier": "anthropic/claude-opus-4-5", "display_name": "Claude Opus 4.5", "context": 200000, "vision": True, "live": False},
            {"identifier": "openai/gpt-4o", "display_name": "GPT-4o", "context": 128000, "vision": True, "live": False},
            {"identifier": "openai/gpt-4o-mini", "display_name": "GPT-4o Mini", "context": 128000, "vision": True, "live": False},
            {"identifier": "meta-llama/llama-3.3-70b-instruct", "display_name": "Llama 3.3 70B Instruct", "context": 131072, "vision": False, "live": False},
            {"identifier": "google/gemini-2.5-flash", "display_name": "Gemini 2.5 Flash (via OR)", "context": 1000000, "vision": True, "live": False},
        ]
    },
    {
        "name": "mistral",
        "display_name": "Mistral AI",
        "models": [
            # Mistral text-only (Pixtral has vision but not widely available)
            {"identifier": "mistral-large-latest", "display_name": "Mistral Large", "context": 128000, "vision": False, "live": False},
            {"identifier": "mistral-small-latest", "display_name": "Mistral Small", "context": 32000, "vision": False, "live": False},
            {"identifier": "codestral-latest", "display_name": "Codestral", "context": 32000, "vision": False, "live": False},
            {"identifier": "pixtral-large-latest", "display_name": "Pixtral Large (Vision)", "context": 128000, "vision": True, "live": False},
        ]
    }
]

def init_db(db: Session) -> None:
    # 0. Ensure schema migration for SQLite if updating existing DB
    if db.bind and db.bind.dialect.name == "sqlite":
        from sqlalchemy import text
        migration_stmts = [
            # Existing migrations
            "ALTER TABLE agents ADD COLUMN enabled_tools TEXT DEFAULT '[]'",
            "ALTER TABLE agents ADD COLUMN tools_config TEXT DEFAULT '{}'",
            "ALTER TABLE agent_versions ADD COLUMN enabled_tools TEXT DEFAULT '[]'",
            "ALTER TABLE agent_versions ADD COLUMN tools_config TEXT DEFAULT '{}'",
            "ALTER TABLE messages ADD COLUMN tools_json TEXT DEFAULT '[]'",
            # New migrations: agent personality, avatar, temperature, max_tokens
            "ALTER TABLE agents ADD COLUMN avatar_url VARCHAR(500)",
            "ALTER TABLE agents ADD COLUMN personality VARCHAR(100) DEFAULT 'balanced'",
            "ALTER TABLE agents ADD COLUMN temperature VARCHAR(10) DEFAULT '0.7'",
            "ALTER TABLE agents ADD COLUMN max_tokens INTEGER DEFAULT 2048",
            # New migrations: model vision + live capability flags
            "ALTER TABLE models ADD COLUMN supports_vision BOOLEAN DEFAULT 0",
            "ALTER TABLE models ADD COLUMN supports_live BOOLEAN DEFAULT 0",
            # New migration: image attachment on messages
            "ALTER TABLE messages ADD COLUMN image_url VARCHAR(500)",
        ]
        for col_def in migration_stmts:
            try:
                db.execute(text(col_def))
                db.commit()
            except Exception:
                db.rollback()

    # 1. Create Default Admin if not exists
    admin = db.query(User).filter(User.email == settings.DEFAULT_ADMIN_EMAIL).first()
    if not admin:
        admin = User(
            email=settings.DEFAULT_ADMIN_EMAIL,
            full_name=settings.DEFAULT_ADMIN_NAME,
            hashed_password=get_password_hash(settings.DEFAULT_ADMIN_PASSWORD),
            role="admin",
            is_active=True
        )
        db.add(admin)
        db.flush()
        
        # Add admin quota
        quota = UserQuota(
            user_id=admin.id,
            monthly_token_limit=10000000,
            tokens_used_this_month=0,
            max_agents=100
        )
        db.add(quota)
        db.commit()
        db.refresh(admin)
    else:
        if admin.role != "admin":
            admin.role = "admin"
            db.commit()

    # 2. Seed Providers and Models
    for prov_data in DEFAULT_PROVIDERS:
        provider = db.query(Provider).filter(Provider.name == prov_data["name"]).first()
        if not provider:
            provider = Provider(
                name=prov_data["name"],
                display_name=prov_data["display_name"],
                is_configured=False
            )
            db.add(provider)
            db.flush()
        
        for m_data in prov_data["models"]:
            model = db.query(Model).filter(Model.model_identifier == m_data["identifier"]).first()
            if not model:
                model = Model(
                    provider_id=provider.id,
                    model_identifier=m_data["identifier"],
                    display_name=m_data["display_name"],
                    context_window=m_data["context"],
                    is_enabled=True,
                    supports_streaming=True,
                    supports_rag=True,
                    supports_vision=m_data.get("vision", False),
                    supports_live=m_data.get("live", False),
                )
                db.add(model)
            else:
                # Update capability flags if they already exist
                model.display_name = m_data["display_name"]
                model.supports_vision = m_data.get("vision", False)
                model.supports_live = m_data.get("live", False)

        # Check if environment key is provided in settings/.env
        from app.services.llm.factory import sync_provider_credential_from_env
        sync_provider_credential_from_env(provider, db, commit=False)
    db.commit()

    # 3. Seed initial default demo agent if none exist
    agent_count = db.query(Agent).count()
    if agent_count == 0:
        first_model = db.query(Model).first()
        demo_agent = Agent(
            creator_id=admin.id,
            name="Precision Assistant",
            slug="precision-assistant",
            description="Autonomous precision-engineered AI agent built with AGENT.STUDIO.",
            base_model_id=first_model.id if first_model else None,
            system_instructions=(
                "You are Precision Assistant, an expert AI created with AGENT.STUDIO.\n"
                "You provide clear, accurate, and concise answers based on verified context.\n"
                "- Always ground your answers in provided documentation when available.\n"
                "- If the documentation does not contain the answer, explicitly state that.\n"
                "- Format responses cleanly with markdown and code blocks."
            ),
            conversation_starters=json.dumps([
                "How does AGENT.STUDIO configure precision RAG agents?",
                "What capabilities are currently enabled on this agent?",
                "Can you summarize the attached knowledge documents?"
            ]),
            capability_rag=True,
            capability_memory=True,
            capability_streaming=True,
            enabled_tools=json.dumps([
                "pdf_extractor", "docx_reader", "excel_processor", "csv_processor",
                "json_parser", "data_cleaner", "duplicate_finder", "calculator",
                "datetime_tool", "chart_generator", "url_validator", "text_summarizer",
                "web_search", "web_fetch"
            ]),
            tools_config=json.dumps({}),
            status="tested",
            current_version=1,
            is_public=True
        )
        db.add(demo_agent)
        db.flush()

        # Create Agent Version 1
        agent_v1 = AgentVersion(
            agent_id=demo_agent.id,
            version_number=1,
            name=demo_agent.name,
            description=demo_agent.description,
            model_identifier=first_model.model_identifier if first_model else "gemini-2.5-flash",
            system_instructions=demo_agent.system_instructions,
            conversation_starters=demo_agent.conversation_starters,
            capabilities=json.dumps({
                "rag": True,
                "memory": True,
                "streaming": True
            }),
            enabled_tools=demo_agent.enabled_tools,
            tools_config=demo_agent.tools_config
        )
        db.add(agent_v1)

        # Create default Knowledge Base for the agent
        kb = KnowledgeBase(
            creator_id=admin.id,
            name="General Knowledge Base",
            description="Default knowledge repository for precision assistant."
        )
        db.add(kb)
        db.flush()
        demo_agent.knowledge_bases.append(kb)
        db.commit()

    # 4. Seed the 12 Core System Tools
    from app.models.tool import SystemTool
    from app.services.tools import registry
    for tool in registry.list_tools():
        existing_tool = db.query(SystemTool).filter(SystemTool.id == tool.id).first()
        if not existing_tool:
            st = SystemTool(
                id=tool.id,
                name=tool.name,
                description=tool.description,
                category=tool.category,
                icon=tool.icon,
                is_enabled=True,
                config_schema=json.dumps(tool.input_schema)
            )
            db.add(st)
        else:
            # Sync description and category while preserving admin's is_enabled switch
            existing_tool.name = tool.name
            existing_tool.description = tool.description
            existing_tool.category = tool.category
            existing_tool.icon = tool.icon
            existing_tool.config_schema = json.dumps(tool.input_schema)
    db.commit()
