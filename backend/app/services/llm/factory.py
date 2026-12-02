from typing import Optional, Tuple
from sqlalchemy.orm import Session
from app.models.provider import Provider, ProviderCredential
from app.core.config import get_env_api_key
from app.core.secrets import get_secret
from app.core.security import decrypt_credential, encrypt_credential, mask_api_key
from app.services.llm.base import BaseLLMAdapter
from app.services.llm.gemini_adapter import GeminiAdapter
from app.services.llm.groq_adapter import GroqAdapter
from app.services.llm.openrouter_adapter import OpenRouterAdapter
from app.services.llm.mistral_adapter import MistralAdapter

ADAPTER_MAP: dict = {
    "gemini": GeminiAdapter,
    "groq": GroqAdapter,
    "openrouter": OpenRouterAdapter,
    "mistral": MistralAdapter,
}


def sync_provider_credential_from_env(provider: Provider, db: Session, commit: bool = True) -> Optional[str]:
    """
    If an API key is configured in .env / environment for `provider`, ensure the
    encrypted DB credential matches it (only writing when missing or changed).
    Returns the plain-text env key if present, else None.
    """
    env_var_name = f"{provider.name.upper()}_API_KEY"
    env_key = get_env_api_key(env_var_name)
    if not env_key:
        return None

    cred = (
        db.query(ProviderCredential)
        .filter(ProviderCredential.provider_id == provider.id)
        .first()
    )
    existing_key = None
    if cred and cred.encrypted_api_key:
        try:
            existing_key = decrypt_credential(cred.encrypted_api_key)
        except Exception:
            existing_key = None

    if existing_key != env_key or not provider.is_configured:
        encrypted = encrypt_credential(env_key)
        hint = mask_api_key(env_key)
        if not cred:
            cred = ProviderCredential(
                provider_id=provider.id,
                encrypted_api_key=encrypted,
                key_hint=hint,
                is_valid=True,
            )
            db.add(cred)
        else:
            cred.encrypted_api_key = encrypted
            cred.key_hint = hint
            cred.is_valid = True
        provider.is_configured = True
        if commit:
            db.commit()

    return env_key


def resolve_provider_api_key(provider: Provider, db: Session) -> Optional[str]:
    """Resolve API key: live .env (synced to DB) -> encrypted DB credential -> Secret Manager."""
    env_key = sync_provider_credential_from_env(provider, db, commit=True)
    if env_key:
        return env_key

    cred = (
        db.query(ProviderCredential)
        .filter(ProviderCredential.provider_id == provider.id)
        .first()
    )
    if cred and cred.encrypted_api_key:
        try:
            return decrypt_credential(cred.encrypted_api_key)
        except Exception as e:
            raise ValueError(
                f"Failed to decrypt credentials for provider '{provider.display_name}': {e}"
            )

    secret_key = get_secret(f"{provider.name.upper()}_API_KEY")
    if secret_key and str(secret_key).strip():
        return str(secret_key).strip()

    return None


def get_llm_adapter(provider_name: str, db: Session) -> BaseLLMAdapter:
    """Instantiate and return the LLM adapter for the given provider name."""
    provider = db.query(Provider).filter(Provider.name == provider_name.lower()).first()
    if not provider:
        raise ValueError(f"Provider '{provider_name}' does not exist in the system.")

    api_key = resolve_provider_api_key(provider, db)

    if not api_key:
        raise ValueError(
            f"Provider '{provider.display_name}' ({provider.name}) is not configured. "
            f"Please add an API key in Admin → Providers or set "
            f"{provider.name.upper()}_API_KEY in your .env file."
        )

    adapter_cls = ADAPTER_MAP.get(provider.name.lower())
    if not adapter_cls:
        raise ValueError(
            f"No adapter implementation found for provider '{provider.name}'. "
            f"Supported providers: {', '.join(ADAPTER_MAP.keys())}"
        )

    return adapter_cls(api_key=api_key)


def get_adapter_for_model(model_identifier: str, db: Session) -> Tuple[BaseLLMAdapter, str]:
    """
    Resolve a model identifier to its provider adapter.

    Returns:
        (adapter_instance, model_identifier) tuple ready for inference calls.

    Raises:
        ValueError if the model is unknown, disabled, or its provider is not configured.
    """
    from app.models.provider import Model

    # Eagerly join the provider so we don't hit lazy-load issues outside of a session scope
    model = (
        db.query(Model)
        .filter(Model.model_identifier == model_identifier)
        .first()
    )
    if not model:
        raise ValueError(
            f"Model '{model_identifier}' is not registered. "
            f"Please check Admin → Models or re-run database initialisation."
        )
    if not model.is_enabled:
        raise ValueError(
            f"Model '{model.display_name}' ({model_identifier}) is currently disabled. "
            f"Enable it in Admin → Providers before use."
        )

    # Access provider via explicit DB query to avoid detached-instance errors
    provider = db.query(Provider).filter(Provider.id == model.provider_id).first()
    if not provider:
        raise ValueError(
            f"Provider for model '{model_identifier}' (provider_id={model.provider_id}) "
            f"not found in the database."
        )

    adapter = get_llm_adapter(provider.name, db)
    return adapter, model.model_identifier
