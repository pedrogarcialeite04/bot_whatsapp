from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # WhatsApp Cloud API
    whatsapp_verify_token: str
    whatsapp_access_token: str
    whatsapp_phone_number_id: str
    whatsapp_api_version: str = "v21.0"
    whatsapp_app_secret: str = ""
    webhook_signature_required: bool = True

    # Groq (extração Llama + Whisper)
    groq_api_key: str
    groq_model: str = "llama-3.3-70b-versatile"
    groq_whisper_model: str = "whisper-large-v3"

    # Redis / fila
    redis_url: str = "redis://localhost:6379/0"
    arq_max_jobs: int = 10
    arq_job_timeout: int = 300

    # Database
    database_url: str

    # Regras de negócio (fallback global)
    monthly_budget_limit: float = 5000.00
    default_timezone: str = "America/Sao_Paulo"

    # Segurança e limites
    rate_limit_per_minute: int = 30

    # UX WhatsApp — botões de resposta rápida (fallback automático para texto)
    whatsapp_interactive_buttons: bool = True

    # Observabilidade (opcional)
    sentry_dsn: str | None = None
    log_level: str = "INFO"

    @property
    def whatsapp_api_base(self) -> str:
        return f"https://graph.facebook.com/{self.whatsapp_api_version}"


settings = Settings()  # type: ignore[call-arg]
