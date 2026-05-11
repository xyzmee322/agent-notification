import html
from typing import Any

import httpx

from tg_alert.config import Settings
from tg_alert.models import AlertEnvelope, AlertPayload


class TelegramDeliveryError(Exception):
    """Ошибка доставки сообщения в Telegram."""


class TelegramMessageFormatter:
    """Форматирует алерт в безопасный Telegram HTML."""

    LEVEL_ICONS = {
        "info": "ℹ️",
        "warning": "⚠️",
        "error": "❌",
        "critical": "🚨",
    }

    def __init__(self, max_length: int = 4096) -> None:
        self._max_length = max_length

    def format(self, payload: AlertPayload, *, agent_id: str, alert_id: str) -> str:
        icon = self.LEVEL_ICONS[payload.level]
        parts = [
            f"<b>{icon} {html.escape(payload.title)}</b>",
            "",
            html.escape(payload.message),
            "",
            f"<b>Источник:</b> {html.escape(payload.source)}",
            f"<b>Агент:</b> {html.escape(agent_id)}",
            f"<b>ID:</b> <code>{html.escape(alert_id)}</code>",
        ]

        if payload.project:
            parts.append(f"<b>Проект:</b> {html.escape(payload.project)}")
        if payload.tags:
            tags = " ".join(f"#{html.escape(tag)}" for tag in payload.tags)
            parts.append(f"<b>Теги:</b> {tags}")
        if payload.url:
            url = html.escape(str(payload.url))
            parts.append(f'<a href="{url}">Открыть ссылку</a>')
        if payload.metadata:
            parts.extend(["", "<b>Контекст:</b>", self._format_metadata(payload.metadata)])

        return self._truncate("\n".join(parts))

    def _format_metadata(self, metadata: dict[str, Any]) -> str:
        rows = []
        for key, value in metadata.items():
            safe_key = html.escape(str(key))
            safe_value = html.escape(str(value))
            rows.append(f"<code>{safe_key}</code>: {safe_value}")
        return "\n".join(rows)

    def _truncate(self, text: str) -> str:
        if len(text) <= self._max_length:
            return text
        return text[: self._max_length - 3].rstrip() + "..."


class TelegramClient:
    """Асинхронный клиент Telegram Bot API."""

    def __init__(self, settings: Settings, http_client: httpx.AsyncClient | None = None) -> None:
        self._settings = settings
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(timeout=settings.telegram_timeout_seconds)
        self._formatter = TelegramMessageFormatter(max_length=settings.telegram_message_max_length)

    async def send_alert(self, envelope: AlertEnvelope) -> None:
        text = self._formatter.format(envelope.payload, agent_id=envelope.agent_id, alert_id=envelope.id)
        for chat_id in self._settings.telegram_chat_ids:
            await self._send_message(chat_id, text)

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def _send_message(self, chat_id: int, text: str) -> None:
        token = self._settings.telegram_bot_token.get_secret_value()
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        try:
            response = await self._client.post(
                url,
                json={
                    "chat_id": chat_id,
                    "text": text,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                },
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise TelegramDeliveryError("telegram_unavailable") from exc

        if not payload.get("ok"):
            raise TelegramDeliveryError("telegram_unavailable")
