from tg_alert.errors import RateLimitExceeded


class RedisRateLimiter:
    """Простой fixed-window limiter на Redis."""

    def __init__(self, redis_client: object) -> None:
        self._redis = redis_client

    async def check(self, key: str, *, limit: int, window_seconds: int) -> None:
        if limit <= 0:
            return

        count = await self._redis.incr(key)
        if count == 1:
            await self._redis.expire(key, window_seconds)
        if count > limit:
            raise RateLimitExceeded()
