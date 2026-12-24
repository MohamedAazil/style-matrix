"""Settings read from the environment, and which features are switched on.

Settings are read fresh on every call, which costs next to nothing and lets
tests change the environment with monkeypatch.setenv.
"""
import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()

LLM_PROVIDERS = ("mock", "anthropic", "openai")

# Feature name -> which provider decides whether it runs live or as a demo.
# Each can be switched off with FEATURE_<NAME>=false.
FEATURES = {
    "daily_push": "push",
    "calendar_sync": "calendar",
    "trips": None,
    "chat_stylist": "llm",
    "order_import": "llm",
    "try_on": "tryon",
    "selfie_logging": None,
    "shopping": "affiliate",
    "resale": "resale",
    "billing": "payments",
    "polls": None,
    "lookbook": None,
    "stylists": "payments",
    "taste_model": None,
    "sustainability": None,
    "b2b_api": None,
}


def env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, ""))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    # LLM. The model id always comes from the environment.
    llm_provider: str
    llm_api_key: str
    llm_model: str
    llm_base_url: str
    llm_max_tokens: int

    # Hosted virtual try-on (Replicate-style predictions API)
    tryon_api_token: str
    tryon_model_version: str
    tryon_api_url: str

    # Mock-or-real providers
    push_provider: str
    calendar_provider: str
    payments_provider: str
    affiliate_provider: str
    resale_provider: str

    # Web Push keys, for when a real push provider is plugged in
    vapid_public_key: str
    vapid_private_key: str
    vapid_subject: str

    payments_webhook_secret: str
    cron_secret: str
    # Where the frontend lives, for share links and redirects
    app_public_url: str
    # Domain of the demo order-forwarding address
    import_email_domain: str


def get_settings() -> Settings:
    provider = os.getenv("LLM_PROVIDER", "mock").strip().lower() or "mock"
    if provider not in LLM_PROVIDERS:
        provider = "mock"
    return Settings(
        llm_provider=provider,
        llm_api_key=os.getenv("LLM_API_KEY", ""),
        llm_model=os.getenv("LLM_MODEL", ""),
        llm_base_url=os.getenv("LLM_BASE_URL", ""),
        llm_max_tokens=env_int("LLM_MAX_TOKENS", 1024),
        tryon_api_token=os.getenv("TRYON_API_TOKEN", ""),
        tryon_model_version=os.getenv("TRYON_MODEL_VERSION", ""),
        tryon_api_url=os.getenv("TRYON_API_URL", "https://api.replicate.com/v1").rstrip("/"),
        push_provider=os.getenv("PUSH_PROVIDER", "mock").strip().lower() or "mock",
        calendar_provider=os.getenv("CALENDAR_PROVIDER", "mock").strip().lower() or "mock",
        payments_provider=os.getenv("PAYMENTS_PROVIDER", "mock").strip().lower() or "mock",
        affiliate_provider=os.getenv("AFFILIATE_PROVIDER", "mock").strip().lower() or "mock",
        resale_provider=os.getenv("RESALE_PROVIDER", "mock").strip().lower() or "mock",
        vapid_public_key=os.getenv("VAPID_PUBLIC_KEY", ""),
        vapid_private_key=os.getenv("VAPID_PRIVATE_KEY", ""),
        vapid_subject=os.getenv("VAPID_SUBJECT", ""),
        payments_webhook_secret=os.getenv("PAYMENTS_WEBHOOK_SECRET", ""),
        cron_secret=os.getenv("CRON_SECRET", ""),
        app_public_url=os.getenv("APP_PUBLIC_URL", "http://localhost:5173").rstrip("/"),
        import_email_domain=os.getenv("IMPORT_EMAIL_DOMAIN", "import.stylematrix.example"),
    )


def llm_configured(settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    return settings.llm_provider != "mock" and bool(settings.llm_api_key) and bool(settings.llm_model)


def tryon_configured(settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    return bool(settings.tryon_api_token) and bool(settings.tryon_model_version)


def feature_enabled(name: str) -> bool:
    if name not in FEATURES:
        raise KeyError(f"Unknown feature: {name}")
    return env_bool(f"FEATURE_{name.upper()}", True)


def provider_status(kind: str | None, settings: Settings) -> tuple[str, str | None]:
    """(mode, provider name) where mode is "live", "demo" or "not_configured"."""
    if kind is None:
        return "live", None
    if kind == "llm":
        # The mock still answers usefully, so an unconfigured LLM means demo, not off
        return ("live" if llm_configured(settings) else "demo"), (settings.llm_provider if llm_configured(settings) else "mock")
    if kind == "tryon":
        return ("live", "hosted") if tryon_configured(settings) else ("not_configured", None)
    provider = getattr(settings, f"{kind}_provider")
    return ("demo" if provider == "mock" else "live"), provider


def features_status() -> dict:
    """What the frontend needs to know to show, hide or label each feature."""
    settings = get_settings()
    features = {}
    for name, kind in FEATURES.items():
        mode, provider = provider_status(kind, settings)
        features[name] = {"enabled": feature_enabled(name), "mode": mode, "provider": provider}
    return {
        "features": features,
        "llm": {"provider": settings.llm_provider, "configured": llm_configured(settings)},
        "push": {"vapid_public_key": settings.vapid_public_key or None},
    }
