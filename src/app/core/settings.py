from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Payment Processor"
    api_key: str = "super-secret-api-key"

    database_url: str = "postgresql+asyncpg://payments:payments@localhost:5433/payments"
    rabbit_url: str = "amqp://payments:payments@localhost:5672/"

    payments_exchange: str = "payments.exchange"
    payments_queue: str = "payments.new"
    payments_dlq: str = "payments.dlq"
    outbox_interval_seconds: float = 1.0


settings = Settings()
