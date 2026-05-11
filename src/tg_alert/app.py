from contextlib import asynccontextmanager
from time import monotonic
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.exceptions import HTTPException

from tg_alert.config import Settings
from tg_alert.errors import PublicError
from tg_alert.models import AlertEnvelope, AlertPayload
from tg_alert.observability import base_event, configure_logging, monotonic_ms, utc_now_iso
from tg_alert.queue import AlertQueue
from tg_alert.rate_limit import RedisRateLimiter
from tg_alert.security import is_timestamp_fresh, verify_signature


def create_app(settings: Settings | None = None, redis_client: object | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        owns_redis = redis_client is None
        if redis_client is None:
            import redis.asyncio as redis

            app.state.redis = redis.from_url(settings.redis_url, decode_responses=True)
        try:
            yield
        finally:
            if owns_redis and app.state.redis is not None:
                await app.state.redis.aclose()

    app = FastAPI(title="TG Alert Gateway", version=settings.version, lifespan=lifespan)
    app.state.settings = settings
    app.state.redis = redis_client

    @app.middleware("http")
    async def wide_event_middleware(request: Request, call_next):
        request_id = request.headers.get("x-request-id") or str(uuid4())
        request.state.request_id = request_id
        started_at = monotonic()
        event = base_event(
            settings,
            "http_request",
            request_id=request_id,
            method=request.method,
            path=request.url.path,
            client_ip=_extract_client_ip(request),
            agent_id=request.headers.get("x-agent-id"),
            status="unknown",
        )
        response = None
        try:
            response = await call_next(request)
            event.update(status="success" if response.status_code < 500 else "failed", http_status=response.status_code)
            return response
        except Exception as exc:
            event.update(
                status="failed",
                http_status=500,
                error_type=type(exc).__name__,
                error_message="Непредвиденная ошибка",
                retryable=True,
            )
            raise
        finally:
            event["duration_ms"] = monotonic_ms(started_at)
            if response is not None:
                response.headers["x-request-id"] = request_id
            _log_http_event(event)

    @app.exception_handler(PublicError)
    async def public_error_handler(request: Request, exc: PublicError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"ok": False, "error": exc.message})

    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"ok": False, "error": "Некорректный формат запроса"})

    @app.exception_handler(ValidationError)
    async def validation_handler(request: Request, exc: ValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"ok": False, "error": "Некорректный формат алерта"})

    @app.exception_handler(HTTPException)
    async def http_error_handler(request: Request, exc: HTTPException) -> JSONResponse:
        message = "Маршрут не найден" if exc.status_code == 404 else "Некорректный запрос"
        return JSONResponse(status_code=exc.status_code, content={"ok": False, "error": message})

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content={"ok": False, "error": "Не удалось обработать запрос. Повторите позже"},
        )

    @app.get("/health")
    async def health() -> dict[str, object]:
        return {"ok": True, "service": settings.service_name}

    @app.get("/ready")
    async def ready(request: Request) -> JSONResponse:
        redis = _get_redis(request)
        try:
            if not await redis.ping():
                raise RuntimeError("redis ping failed")
        except Exception as exc:
            raise PublicError(503, "Сервис временно недоступен") from exc
        return JSONResponse(status_code=200, content={"ok": True})

    @app.post("/v1/alerts", status_code=202)
    async def create_alert(request: Request) -> JSONResponse:
        redis = _get_redis(request)
        raw_body = await request.body()
        if len(raw_body) > settings.max_body_bytes:
            raise PublicError(413, "Запрос слишком большой")

        limiter = RedisRateLimiter(redis)
        await limiter.check(
            "rl:global",
            limit=settings.global_rate_limit,
            window_seconds=settings.global_rate_limit_window_seconds,
        )
        await limiter.check(
            f"rl:ip:{_extract_client_ip(request)}",
            limit=settings.ip_rate_limit,
            window_seconds=settings.ip_rate_limit_window_seconds,
        )

        agent_id = request.headers.get("x-agent-id", "")
        timestamp = request.headers.get("x-timestamp", "")
        nonce = request.headers.get("x-nonce", "")
        signature = request.headers.get("x-signature", "")
        secret = settings.agent_secrets.get(agent_id)

        if not agent_id or not timestamp or not nonce or not signature or secret is None:
            raise PublicError(401, "Не удалось проверить запрос")
        if not is_timestamp_fresh(timestamp, window_seconds=settings.timestamp_window_seconds):
            raise PublicError(401, "Запрос устарел или некорректен")
        if not verify_signature(secret.get_secret_value(), timestamp, nonce, raw_body, signature):
            raise PublicError(401, "Не удалось проверить запрос")

        if not await redis.set(f"nonce:{agent_id}:{nonce}", "1", ex=settings.nonce_ttl_seconds, nx=True):
            raise PublicError(409, "Запрос уже был обработан")

        await limiter.check(
            f"rl:agent:{agent_id}",
            limit=settings.agent_rate_limit,
            window_seconds=settings.agent_rate_limit_window_seconds,
        )

        try:
            payload = AlertPayload.model_validate_json(raw_body)
        except ValidationError as exc:
            raise PublicError(422, "Некорректный формат алерта") from exc

        alert_id = str(uuid4())
        if payload.dedupe_key:
            dedupe_created = await redis.set(
                f"dedupe:{agent_id}:{payload.dedupe_key}",
                "1",
                ex=settings.dedupe_ttl_seconds,
                nx=True,
            )
            if not dedupe_created:
                return JSONResponse(status_code=202, content={"ok": True, "id": alert_id, "status": "deduplicated"})

        envelope = AlertEnvelope(
            id=alert_id,
            request_id=request.state.request_id,
            agent_id=agent_id,
            received_at=utc_now_iso(),
            payload=payload,
        )
        queue = AlertQueue(redis, stream_name=settings.alert_stream_name, max_len=settings.alert_stream_max_len)
        await queue.enqueue(envelope)
        return JSONResponse(status_code=202, content={"ok": True, "id": alert_id, "status": "queued"})

    return app


def _get_redis(request: Request) -> object:
    redis_client = request.app.state.redis
    if redis_client is None:
        raise PublicError(503, "Сервис временно недоступен")
    return redis_client


def _extract_client_ip(request: Request) -> str:
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        return forwarded_for.split(",", 1)[0].strip()
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()
    return request.client.host if request.client else "unknown"


def _log_http_event(event: dict[str, object]) -> None:
    from loguru import logger

    if event.get("status") == "failed":
        logger.bind(**event).error("wide_event")
    else:
        logger.bind(**event).info("wide_event")
