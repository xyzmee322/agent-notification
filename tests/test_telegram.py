from tg_alert.models import AlertPayload
from tg_alert.telegram import TelegramMessageFormatter


def test_telegram_message_escapes_html() -> None:
    payload = AlertPayload(
        title="<b>Deploy</b>",
        message="5 > 3 & <script>",
        level="error",
        source="codex",
        project="tg-alert",
        tags=["ci"],
    )

    text = TelegramMessageFormatter().format(payload, agent_id="agent-a", alert_id="alert-1")

    assert "&lt;b&gt;Deploy&lt;/b&gt;" in text
    assert "5 &gt; 3 &amp; &lt;script&gt;" in text
    assert "<script>" not in text


def test_telegram_message_fits_telegram_limit() -> None:
    payload = AlertPayload(
        title="Long alert",
        message="x" * 4000,
        level="critical",
        source="claude",
    )

    text = TelegramMessageFormatter(max_length=4096).format(payload, agent_id="agent-a", alert_id="alert-1")

    assert len(text) <= 4096
    assert text.endswith("...")
