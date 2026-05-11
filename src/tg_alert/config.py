import json
from typing import Any

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Настройки приложения из окружения."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
        case_sensitive=False,
    )

    service_name: str = "tg-alert"
    environment: str = "local"
    version: str = "0.1.0"
    commit_hash: str = "unknown"
    log_level: str = "INFO"
    public_base_url: str = "http://localhost:8000"

    redis_url: str = "redis://redis:6379/0"
    alert_stream_name: str = "alerts:telegram"
    alert_stream_max_len: int = 10_000
    worker_consumer_group: str = "telegram-delivery"
    worker_consumer_name: str = "worker-1"
    worker_block_ms: int = 5_000
    worker_batch_size: int = 10
    worker_pending_idle_ms: int = 60_000

    agent_secrets: dict[str, SecretStr] = Field(default_factory=dict)
    telegram_bot_token: SecretStr = Field(repr=False)
    telegram_chat_ids: list[int] = Field(default_factory=list)

    max_body_bytes: int = 32 * 1024
    timestamp_window_seconds: int = 300
    nonce_ttl_seconds: int = 600
    dedupe_ttl_seconds: int = 300

    global_rate_limit: int = 600
    global_rate_limit_window_seconds: int = 60
    ip_rate_limit: int = 60
    ip_rate_limit_window_seconds: int = 60
    agent_rate_limit: int = 120
    agent_rate_limit_window_seconds: int = 60

    telegram_timeout_seconds: float = 10.0
    telegram_retry_delays_seconds: list[int] = Field(default_factory=lambda: [5, 20, 60, 300, 900])
    telegram_retry_jitter_seconds: float = 1.5
    telegram_message_max_length: int = 4096

    @field_validator("agent_secrets", mode="before")
    @classmethod
    def parse_agent_secrets(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value

        stripped = value.strip()
        if not stripped:
            return {}

        if stripped.startswith("{"):
            return json.loads(stripped)

        result: dict[str, str] = {}
        for pair in stripped.split(","):
            agent_id, separator, secret = pair.partition(":")
            if separator and agent_id.strip() and secret.strip():
                result[agent_id.strip()] = secret.strip()
        return result

    @field_validator("telegram_chat_ids", "telegram_retry_delays_seconds", mode="before")
    @classmethod
    def parse_int_list(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value

        stripped = value.strip()
        if not stripped:
            return []

        if stripped.startswith("["):
            return json.loads(stripped)

        return [int(item.strip()) for item in stripped.split(",") if item.strip()]
