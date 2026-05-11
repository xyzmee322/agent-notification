from typing import Any

import pytest

from tg_alert.config import Settings
from tg_alert.models import AlertEnvelope, AlertPayload
from tg_alert.telegram import TelegramDeliveryError
from tg_alert.worker import deliver_with_retries


class FakeTelegramClient:
    def __init__(self, failures_before_success: int) -> None:
        self.failures_before_success = failures_before_success
        self.attempts = 0

    async def send_alert(self, envelope: AlertEnvelope) -> None:
        self.attempts += 1
        if self.attempts <= self.failures_before_success:
            raise TelegramDeliveryError("telegram_unavailable")


async def fake_sleep(seconds: float) -> None:
    return None


def make_settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "agent_secrets": {"agent-a": "top-secret"},
        "telegram_bot_token": "telegram-token",
        "telegram_chat_ids": [123],
        "telegram_retry_delays_seconds": [5, 20, 60, 300, 900],
        "telegram_retry_jitter_seconds": 0,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def make_envelope() -> AlertEnvelope:
    return AlertEnvelope(
        id="alert-1",
        request_id="request-1",
        agent_id="agent-a",
        received_at="2026-05-11T12:00:00Z",
        payload=AlertPayload(
            title="Deploy failed",
            message="Tests failed on staging",
            level="error",
            source="codex",
        ),
    )


@pytest.mark.asyncio
async def test_worker_retries_telegram_delivery_until_success() -> None:
    client = FakeTelegramClient(failures_before_success=2)

    result = await deliver_with_retries(
        make_envelope(),
        telegram_client=client,
        settings=make_settings(),
        sleep=fake_sleep,
    )

    assert result.delivered
    assert result.attempts == 3
    assert client.attempts == 3


@pytest.mark.asyncio
async def test_worker_stops_after_configured_retry_attempts() -> None:
    client = FakeTelegramClient(failures_before_success=10)

    result = await deliver_with_retries(
        make_envelope(),
        telegram_client=client,
        settings=make_settings(),
        sleep=fake_sleep,
    )

    assert not result.delivered
    assert result.attempts == 5
    assert client.attempts == 5
