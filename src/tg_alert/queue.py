from tg_alert.models import AlertEnvelope


class AlertQueue:
    """Очередь алертов поверх Redis Stream."""

    def __init__(self, redis_client: object, *, stream_name: str, max_len: int) -> None:
        self._redis = redis_client
        self._stream_name = stream_name
        self._max_len = max_len

    async def enqueue(self, envelope: AlertEnvelope) -> str:
        return await self._redis.xadd(
            self._stream_name,
            {"event": envelope.model_dump_json()},
            maxlen=self._max_len,
            approximate=True,
        )
