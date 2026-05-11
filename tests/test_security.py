import time

from tg_alert.security import calculate_signature, is_timestamp_fresh, verify_signature


def test_valid_hmac_signature_passes() -> None:
    body = b'{"title":"Deploy failed"}'
    timestamp = str(int(time.time()))
    nonce = "nonce-1"

    signature = calculate_signature("top-secret", timestamp, nonce, body)

    assert signature.startswith("sha256=")
    assert verify_signature("top-secret", timestamp, nonce, body, signature)


def test_invalid_hmac_signature_fails() -> None:
    body = b'{"title":"Deploy failed"}'
    timestamp = str(int(time.time()))
    nonce = "nonce-1"
    signature = calculate_signature("top-secret", timestamp, nonce, body)

    assert not verify_signature("another-secret", timestamp, nonce, body, signature)


def test_old_timestamp_is_not_fresh() -> None:
    now = int(time.time())

    assert not is_timestamp_fresh(str(now - 600), now=now, window_seconds=300)
