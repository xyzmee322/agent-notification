# TG Alert Gateway

Компактный публичный шлюз для алертов от агентов в Telegram. Агент отправляет подписанный `POST /v1/alerts`, сервис проверяет HMAC, nonce и rate limit, кладет событие в Redis Stream, а worker доставляет сообщение с retry.

## Быстрый старт

1. Скопируй `.env.example` в `.env`
2. Заполни `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_IDS`, `AGENT_SECRETS`
3. Запусти локально:

```powershell
docker compose -f docker-compose.dev.yml up --build
```

Проверка:

```powershell
curl http://localhost:8000/health
```

## Документация

- [Как пользоваться сервисом](docs/usage.md)
- [Компактная подсказка для агентов](docs/agent-rule.md)

Файл [rules/skills/alert-gateway.md](rules/skills/alert-gateway.md) содержит такую же короткую подсказку для прямого подключения в контекст агента.
