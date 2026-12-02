import os
from typing import Dict, List, Optional, Tuple
from dotenv import dotenv_values
from pydantic_settings import BaseSettings

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROOT_ENV_PATH = os.path.join(os.path.dirname(BACKEND_DIR), ".env")
BACKEND_ENV_PATH = os.path.join(BACKEND_DIR, ".env")

class Settings(BaseSettings):
    PROJECT_NAME: str = "AGENT.STUDIO"
    API_V1_STR: str = "/api"
    SECRET_KEY: str = "agent-studio-super-secret-jwt-key-2026-production-ready"
    ENCRYPTION_MASTER_KEY: str = "agent-studio-master-encryption-key-32-chars!!"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24 hours
    INVITATION_TOKEN_EXPIRE_HOURS: int = 72  # 3 days
    
    # Database
    DATABASE_URL: str = "sqlite:///./agent_studio.db"
    
    # Upload storage directory
    STORAGE_DIR: str = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "uploads")
    
    # Optional Production Frontend Domain
    FRONTEND_URL: Optional[str] = None

    # Supabase (Optional persistent document storage & PostgreSQL)
    SUPABASE_URL: Optional[str] = None
    SUPABASE_SERVICE_ROLE_KEY: Optional[str] = None
    SUPABASE_STORAGE_BUCKET: str = "agent-documents"

    # Firebase & Google Cloud
    FIREBASE_PROJECT_ID: Optional[str] = "agent-studio-def1d"
    FIREBASE_CREDENTIALS_PATH: Optional[str] = None
    FIREBASE_CREDENTIALS_JSON: Optional[str] = None
    USE_FIRESTORE: bool = True

    # CORS
    BACKEND_CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "https://agent-studio-def1d.web.app",
        "https://agent-studio-def1d.firebaseapp.com"
    ]
    CORS_ORIGINS: Optional[str] = None

    # Default Seed Administrator
    DEFAULT_ADMIN_EMAIL: str = "manikandan10bs@gmail.com"
    DEFAULT_ADMIN_PASSWORD: str = "Admin@Studio2026"
    DEFAULT_ADMIN_NAME: str = "Platform Administrator"

    # Provider API Keys (optional in .env, seamlessly auto-synced to encrypted DB)
    GEMINI_API_KEY: Optional[str] = None
    GROQ_API_KEY: Optional[str] = None
    OPENROUTER_API_KEY: Optional[str] = None
    MISTRAL_API_KEY: Optional[str] = None
    # Gemini Live API - same key as GEMINI_API_KEY (kept separate for clarity)
    GEMINI_LIVE_API_KEY: Optional[str] = None

    class Config:
        env_file = (ROOT_ENV_PATH, BACKEND_ENV_PATH, ".env")
        case_sensitive = True
        extra = "allow"

settings = Settings()

_env_cache: Dict[str, str] = {}
_env_mtimes: Tuple[Optional[float], Optional[float]] = (None, None)


def _load_latest_env() -> Dict[str, str]:
    """Reload .env values whenever either root or backend .env changes on disk."""
    global _env_cache, _env_mtimes
    mtimes = (
        os.path.getmtime(ROOT_ENV_PATH) if os.path.exists(ROOT_ENV_PATH) else None,
        os.path.getmtime(BACKEND_ENV_PATH) if os.path.exists(BACKEND_ENV_PATH) else None,
    )
    if mtimes != _env_mtimes:
        merged: Dict[str, str] = {}
        for path in (ROOT_ENV_PATH, BACKEND_ENV_PATH):
            if os.path.exists(path):
                for k, v in dotenv_values(path).items():
                    if v is not None:
                        merged[k] = v
        _env_cache = merged
        _env_mtimes = mtimes
    return _env_cache


def get_env_api_key(env_var_name: str) -> Optional[str]:
    """
    Resolve an API key from the latest .env file on disk, falling back to
    process environment variables and loaded Settings.
    """
    env_map = _load_latest_env()
    val = env_map.get(env_var_name)
    if val is not None and val.strip():
        cleaned = val.strip()
        if hasattr(settings, env_var_name):
            setattr(settings, env_var_name, cleaned)
        return cleaned

    os_val = os.getenv(env_var_name)
    if os_val and os_val.strip():
        return os_val.strip()

    setting_val = getattr(settings, env_var_name, None)
    if setting_val and str(setting_val).strip():
        return str(setting_val).strip()

    return None
