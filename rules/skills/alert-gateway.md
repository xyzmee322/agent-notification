# Alert Gateway Rule

Используй этот сервис, чтобы отправить короткий алерт человеку в Telegram. Не используй его для логов, больших отчетов и секретов.

## Env placeholders

```env
ALERT_GATEWAY_URL="<https://alerts.example.com>"
ALERT_AGENT_ID="<agent-id>"
ALERT_AGENT_SECRET="<agent-secret>"
ALERT_SOURCE="<codex|claude|server-job>"
ALERT_PROJECT="<project-name>"
```

`ALERT_AGENT_SECRET` никогда не выводи в ответ, файл, лог или traceback.

## Request

`POST ${ALERT_GATEWAY_URL}/v1/alerts`

Headers:

- `X-Agent-Id`: `${ALERT_AGENT_ID}`
- `X-Timestamp`: Unix timestamp в секундах
- `X-Nonce`: новый UUID на каждый запрос
- `X-Signature`: `sha256=<hex>`

Body:

```json
{
  "title": "Short title",
  "message": "What happened and what needs attention",
  "level": "warning",
  "source": "<ALERT_SOURCE>",
  "project": "<ALERT_PROJECT>",
  "tags": ["agent"],
  "dedupe_key": "optional-stable-key"
}
```

`level`: `info`, `warning`, `error`, `critical`.

## Signing

Подписывай сырой JSON body без изменения пробелов:

```text
payload = b"v1." + timestamp + b"." + nonce + b"." + raw_body
signature = "sha256=" + HMAC_SHA256(ALERT_AGENT_SECRET, payload)
```

При ошибке покажи только понятный результат отправки. Не показывай secret, полный signature, stack trace и внутренние ошибки HTTP-клиента.
