import asyncio
import random
from dataclasses import dataclass
from time import monotonic
from typing import Awaitable, Callable

from loguru import logger
from redis.exceptions import ResponseError

from tg_alert.config import Settings
from tg_alert.models import AlertEnvelope
from tg_alert.observability import base_event, monotonic_ms
from tg_alert.telegram import TelegramClient, TelegramDeliveryError

SleepFunc = Callable[[float], Awaitable[None]]


@dataclass(frozen=True)
class DeliveryResult:
    delivered: bool
    attempts: int


async def deliver_with_retries(
    envelope: AlertEnvelope,
    *,
    telegram_client: object,
    settings: Settings,
    sleep: SleepFunc = asyncio.sleep,
) -> DeliveryResult:
    """Доставляет алерт в Telegram с backoff retry."""

    delays = settings.telegram_retry_delays_seconds
    attempts_limit = len(delays)
    attempts = 0

    for index in range(attempts_limit):
        attempts = index + 1
        try:
            await telegram_client.send_alert(envelope)
            return DeliveryResult(delivered=True, attempts=attempts)
        except TelegramDeliveryError:
            if attempts >= attempts_limit:
                break
            await sleep(delays[index] + _jitter(settings.telegram_retry_jitter_seconds))

    return DeliveryResult(delivered=False, attempts=attempts)


async def run_worker(settings: Settings) -> None:
    """Запускает бесконечный worker доставки Telegram."""

    import redis.asyncio as redis

    redis_client = redis.from_url(settings.redis_url, decode_responses=True)
    telegram_client = TelegramClient(settings)
    try:
        await _ensure_consumer_group(redis_client, settings)
        while True:
            await _process_next_batch(redis_client, telegram_client, settings)
    finally:
        await telegram_client.close()
        await redis_client.aclose()


async def _ensure_consumer_group(redis_client: object, settings: Settings) -> None:
    try:
        await redis_client.xgroup_create(
            settings.alert_stream_name,
            settings.worker_consumer_group,
            id="0",
            mkstream=True,
        )
    except ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise


async def _process_next_batch(redis_client: object, telegram_client: TelegramClient, settings: Settings) -> None:
    response = await redis_client.xreadgroup(
        settings.worker_consumer_group,
        settings.worker_consumer_name,
        {settings.alert_stream_name: ">"},
        count=settings.worker_batch_size,
        block=settings.worker_block_ms,
    )
    for _, messages in response:
        for message_id, fields in messages:
            await _process_message(redis_client, telegram_client, settings, message_id, fields)


async def _process_message(
    redis_client: object,
    telegram_client: TelegramClient,
    settings: Settings,
    message_id: str,
    fields: dict[str, str],
) -> None:
    envelope = AlertEnvelope.model_validate_json(fields["event"])
    started_at = monotonic()
    result = await deliver_with_retries(envelope, telegram_client=telegram_client, settings=settings)
    event = base_event(
        settings,
        "telegram_delivery",
        request_id=envelope.request_id,
        alert_id=envelope.id,
        agent_id=envelope.agent_id,
        stream_id=message_id,
        attempts=result.attempts,
        duration_ms=monotonic_ms(started_at),
        status="success" if result.delivered else "failed",
    )

    if result.delivered:
        logger.bind(**event).info("wide_event")
    else:
        failure_event = {**event, "event": "telegram_delivery_failed", "retryable": False}
        logger.bind(**failure_event).error("wide_event")

    await redis_client.xack(settings.alert_stream_name, settings.worker_consumer_group, message_id)


def _jitter(max_seconds: float) -> float:
    if max_seconds <= 0:
        return 0
    return random.uniform(0, max_seconds)
