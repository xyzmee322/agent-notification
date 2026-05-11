import sys
from datetime import UTC, datetime
from time import monotonic
from typing import Any

from loguru import logger

from tg_alert.config import Settings


def utc_now_iso() -> str:
    """Возвращает текущее UTC-время в ISO 8601."""

    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def monotonic_ms(started_at: float) -> int:
    """Возвращает длительность операции в миллисекундах."""

    return round((monotonic() - started_at) * 1000)


def configure_logging(settings: Settings) -> None:
    """Настраивает JSON-логи в stdout."""

    logger.remove()
    logger.add(
        sys.stdout,
        level=settings.log_level,
        serialize=True,
        backtrace=False,
        diagnose=False,
    )


def base_event(settings: Settings, event_name: str, **fields: Any) -> dict[str, Any]:
    """Создает базовое wide event событие."""

    return {
        "timestamp": utc_now_iso(),
        "event": event_name,
        "service": settings.service_name,
        "environment": settings.environment,
        "version": settings.version,
        "commit_hash": settings.commit_hash,
        **fields,
    }
