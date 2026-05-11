# Использование TG Alert Gateway

Сервис принимает алерты от Codex, Claude и других агентов через публичный API и доставляет их в Telegram. Он заменяет большой MCP там, где агенту достаточно отправить короткое уведомление.

## Настройка

Создай `.env` на основе `.env.example`:

```env
TELEGRAM_BOT_TOKEN=123456:replace-me
TELEGRAM_CHAT_IDS=[123456789]
AGENT_SECRETS={"codex-local":"long-random-secret"}
ALERT_GATEWAY_HOST=alerts.example.com
```

`AGENT_SECRETS` хранит пары `agent_id -> secret`. Для разных серверов и агентов лучше выдавать разные `agent_id` и secret.

## Локальный запуск

```powershell
docker compose -f docker-compose.dev.yml up --build
```

Проверки:

```powershell
curl http://localhost:8000/health
curl http://localhost:8000/ready
```

## API

`POST /v1/alerts`

Headers:

- `X-Agent-Id`
- `X-Timestamp`
- `X-Nonce`
- `X-Signature`

Тело:

```json
{
  "title": "Deploy failed",
  "message": "Tests failed on staging",
  "level": "error",
  "source": "codex",
  "project": "tg-alert",
  "tags": ["deploy"],
  "dedupe_key": "deploy:tg-alert:123"
}
```

Ответ при успехе:

```json
{
  "ok": true,
  "id": "alert-id",
  "status": "queued"
}
```

## Подпись

Подписывается сырой JSON body:

```text
payload_to_sign = b"v1." + timestamp + b"." + nonce + b"." + raw_body
signature = "sha256=" + hmac_sha256(agent_secret, payload_to_sign).hexdigest()
```

`timestamp` живет 5 минут, `nonce` нельзя повторять. Секреты нельзя писать в логи.

## Production

Продакшен запускается через `docker-compose.yml`. API публикуется через Traefik, Redis не имеет публичного порта.

```powershell
docker compose -f docker-compose.yml config
```

Для Portainer задай переменные окружения в UI или через `.env`.
