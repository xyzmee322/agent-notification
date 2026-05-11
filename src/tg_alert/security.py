import hashlib
import hmac
import time


def build_signature_payload(timestamp: str, nonce: str, raw_body: bytes) -> bytes:
    """Собирает каноническое тело для подписи."""

    return b"v1." + timestamp.encode() + b"." + nonce.encode() + b"." + raw_body


def calculate_signature(secret: str, timestamp: str, nonce: str, raw_body: bytes) -> str:
    """Возвращает HMAC SHA-256 подпись запроса."""

    digest = hmac.new(
        secret.encode(),
        build_signature_payload(timestamp, nonce, raw_body),
        hashlib.sha256,
    ).hexdigest()
    return f"sha256={digest}"


def verify_signature(secret: str, timestamp: str, nonce: str, raw_body: bytes, signature: str) -> bool:
    """Проверяет подпись без утечки времени сравнения."""

    if not signature.startswith("sha256="):
        return False

    expected = calculate_signature(secret, timestamp, nonce, raw_body)
    return hmac.compare_digest(expected, signature)


def is_timestamp_fresh(timestamp: str, *, now: int | None = None, window_seconds: int = 300) -> bool:
    """Проверяет, что запрос находится в допустимом временном окне."""

    try:
        request_time = int(timestamp)
    except (TypeError, ValueError):
        return False

    current_time = int(time.time()) if now is None else now
    return abs(current_time - request_time) <= window_seconds
