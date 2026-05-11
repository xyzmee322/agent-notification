import json
import time
from collections import defaultdict
from typing import Any

import httpx
import pytest

from tg_alert.app import create_app
from tg_alert.config import Settings
from tg_alert.security import calculate_signature


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, Any] = {}
        self.streams: dict[str, list[tuple[str, dict[str, str]]]] = defaultdict(list)
        self.expirations: dict[str, int] = {}
        self.ping_ok = True

    async def incr(self, key: str) -> int:
        self.values[key] = int(self.values.get(key, 0)) + 1
        return int(self.values[key])

    async def expire(self, key: str, seconds: int) -> bool:
        self.expirations[key] = seconds
        return True

    async def set(self, key: str, value: str, ex: int | None = None, nx: bool = False) -> bool:
        if nx and key in self.values:
            return False
        self.values[key] = value
        if ex is not None:
            self.expirations[key] = ex
        return True

    async def xadd(
        self,
        name: str,
        fields: dict[str, str],
        maxlen: int | None = None,
        approximate: bool = True,
    ) -> str:
        stream_id = f"{len(self.streams[name]) + 1}-0"
        self.streams[name].append((stream_id, fields))
        return stream_id

    async def ping(self) -> bool:
        return self.ping_ok


def make_settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "agent_secrets": {"agent-a": "top-secret"},
        "telegram_bot_token": "telegram-token",
        "telegram_chat_ids": [123],
        "global_rate_limit": 100,
        "ip_rate_limit": 100,
        "agent_rate_limit": 100,
    }
    defaults.update(overrides)
    return Settings(**defaults)


async def post_signed_alert(
    client: httpx.AsyncClient,
    secret: str = "top-secret",
    agent_id: str = "agent-a",
    nonce: str = "nonce-1",
    payload: dict[str, Any] | None = None,
) -> httpx.Response:
    body = json.dumps(
        payload
        or {
            "title": "Deploy failed",
            "message": "Tests failed on staging",
            "level": "error",
            "source": "codex",
        },
        separators=(",", ":"),
    ).encode()
    timestamp = str(int(time.time()))
    signature = calculate_signature(secret, timestamp, nonce, body)
    return await client.post(
        "/v1/alerts",
        content=body,
        headers={
            "content-type": "application/json",
            "x-agent-id": agent_id,
            "x-timestamp": timestamp,
            "x-nonce": nonce,
            "x-signature": signature,
        },
    )


@pytest.mark.asyncio
async def test_valid_alert_is_queued_to_redis_stream() -> None:
    redis = FakeRedis()
    settings = make_settings()
    app = create_app(settings=settings, redis_client=redis)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await post_signed_alert(client)

    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    assert len(redis.streams[settings.alert_stream_name]) == 1


@pytest.mark.asyncio
async def test_invalid_signature_returns_public_error_without_technical_details() -> None:
    redis = FakeRedis()
    app = create_app(settings=make_settings(), redis_client=redis)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await post_signed_alert(client, secret="wrong-secret")

    body = response.json()
    assert response.status_code == 401
    assert body == {"ok": False, "error": "Не удалось проверить запрос"}
    assert "Traceback" not in body["error"]
    assert "HTTP" not in body["error"]


@pytest.mark.asyncio
async def test_reused_nonce_is_rejected() -> None:
    redis = FakeRedis()
    app = create_app(settings=make_settings(), redis_client=redis)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        first = await post_signed_alert(client)
        second = await post_signed_alert(client)

    assert first.status_code == 202
    assert second.status_code == 409
    assert second.json()["error"] == "Запрос уже был обработан"


@pytest.mark.asyncio
async def test_agent_rate_limit_rejects_extra_request() -> None:
    redis = FakeRedis()
    app = create_app(settings=make_settings(agent_rate_limit=1), redis_client=redis)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        first = await post_signed_alert(client, nonce="nonce-1")
        second = await post_signed_alert(client, nonce="nonce-2")

    assert first.status_code == 202
    assert second.status_code == 429
    assert second.json()["error"] == "Слишком много запросов. Повторите позже"


@pytest.mark.asyncio
async def test_ip_rate_limit_rejects_extra_request_before_auth() -> None:
    redis = FakeRedis()
    app = create_app(settings=make_settings(ip_rate_limit=1), redis_client=redis)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        first = await post_signed_alert(client, secret="wrong-secret", nonce="nonce-1")
        second = await post_signed_alert(client, secret="wrong-secret", nonce="nonce-2")

    assert first.status_code == 401
    assert second.status_code == 429
    assert second.json()["error"] == "Слишком много запросов. Повторите позже"


@pytest.mark.asyncio
async def test_oversized_body_is_rejected() -> None:
    redis = FakeRedis()
    app = create_app(settings=make_settings(max_body_bytes=16), redis_client=redis)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/v1/alerts", content=b"x" * 17)

    assert response.status_code == 413
    assert response.json()["error"] == "Запрос слишком большой"


@pytest.mark.asyncio
async def test_ready_checks_redis() -> None:
    redis = FakeRedis()
    app = create_app(settings=make_settings(), redis_client=redis)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        ok_response = await client.get("/ready")
        redis.ping_ok = False
        failed_response = await client.get("/ready")

    assert ok_response.status_code == 200
    assert failed_response.status_code == 503
    assert failed_response.json()["error"] == "Сервис временно недоступен"
