# Test Payment Service

Готовый каркас проекта под тестовое задание "Асинхронный сервис процессинга платежей".

## Что реализовано

- FastAPI API:
  - `POST /api/v1/payments` (требует `Idempotency-Key` и `X-API-Key`)
  - `GET /api/v1/payments/{payment_id}`
- Модели БД `payments` и `outbox`
- Outbox pattern: при создании платежа событие пишется в `outbox`, затем публикуется в RabbitMQ
- Consumer:
  - читает `payments.new`
  - эмулирует процессинг с задержкой 2-5 сек (90% успех, 10% ошибка)
  - обновляет статус платежа
  - отправляет webhook
  - retry webhook: ровно 3 суммарные попытки через `payments.retry` с экспоненциальной задержкой (1s -> 2s), по 1 HTTP попытке на каждую доставку сообщения
  - финальный фейл уходит в `payments.dlq` через broker-level DLX (`payments.dlx`)
- Outbox publisher:
  - вычитывает события из таблицы `outbox` со статусом `pending`
  - публикует в `payments.exchange`
  - после 3 неудачных попыток отправляет событие в `outbox.dlq`
- Outbox re-drive worker:
  - читает `outbox.dlq`
  - возвращает событие в `outbox` со статусом `pending` для повторной публикации
- Docker Compose: `postgres`, `rabbitmq`, `api`, `consumer`
  - `consumer` — обработка платежей + webhook
  - `outbox_publisher` — отдельный процесс, вычитывающий `outbox` и публикующий события в RabbitMQ
  - `outbox_redrive` — отдельный процесс re-drive для `outbox.dlq`

## Запуск

Из корня `test_payment_service`:

```bash
docker compose up --build -d
```

RabbitMQ пользователь `payments/payments`, права и топология очередей/обменников создаются автоматически из `rabbitmq/definitions.json` (ручной `rabbitmqctl add_user` не требуется).

Если нужно полностью сбросить контейнеры и volumes (например, после смены topology или «залипшего» брокера), см. раздел **Чистая переустановка** в Troubleshooting — команда с `-v` **удаляет данные PostgreSQL**.

Миграции применяются автоматически при старте `api` (`alembic upgrade head` в entrypoint).

Проверить, что все сервисы запущены:

```bash
docker compose ps
```

Ожидается `Up` для: `api`, `consumer`, `outbox_publisher`, `outbox_redrive`, `postgres`, `rabbitmq`.

## Пример создания платежа

```bash
curl -X POST http://localhost:8001/api/v1/payments \
  -H "Content-Type: application/json" \
  -H "X-API-Key: super-secret-api-key" \
  -H "Idempotency-Key: pay-123" \
  -d '{
    "amount": 1200.50,
    "currency": "RUB",
    "description": "Order #42",
    "metadata": {"order_id": 42},
    "webhook_url": "https://webhook.site/your-id"
  }'
```

`webhook_url` должен быть доступен из контейнера `consumer` (например, публичный HTTPS URL). `localhost` из `consumer` указывает на сам контейнер, а не на хост.

## Проверка платежа

```bash
curl -X GET http://localhost:8001/api/v1/payments/<payment_id> \
  -H "X-API-Key: super-secret-api-key"
```

## RabbitMQ topology

- Exchanges: `payments.exchange`, `payments.retry.exchange`, `payments.dlx`, `outbox.dlx`
- Queues:
  - `payments.new` (`x-dead-letter-exchange=payments.dlx`)
  - `payments.retry` (DLX обратно в `payments.exchange`, задержка задается per-message параметром `expiration`)
  - `payments.dlq`
  - `outbox.dlq`
- Все bindings и аргументы очередей загружаются из `rabbitmq/definitions.json`

## Retry semantics

- Обработка webhook выполняется максимум в 3 попытки суммарно.
- Каждая доставка сообщения в `payments.new` делает ровно одну HTTP попытку webhook.
- При неуспехе событие публикуется в `payments.retry` с `expiration` (экспоненциально: 1s -> 2s), после чего возвращается обратно в `payments.new`.
- После 3-й неуспешной попытки сообщение попадает в `payments.dlq`.

## Гарантии

- **Idempotency**: `Idempotency-Key` обязателен для `POST /api/v1/payments`, в БД есть `UNIQUE` индекс по `idempotency_key`.
- **Race-safe создание**: при конкурентных запросах с одинаковым `Idempotency-Key` конфликт `UNIQUE` перехватывается, после чего возвращается уже созданный платеж.
- **Outbox consistency**: платеж и outbox-событие создаются в одной транзакции, что исключает создание платежа без постановки события в outbox.
- **At-least-once публикация в брокер**: отдельный `outbox_publisher` процесс периодически вычитывает `outbox` и публикует pending-события в RabbitMQ.
- **Outbox DLQ + re-drive**: после 3 неудачных публикаций outbox-событие уходит в `outbox.dlq`, откуда `outbox_redrive` возвращает его в `pending` для повторной отправки.

## Smoke test (1-2 минуты)

1. Поднять окружение:

```bash
docker compose up --build -d
```

2. Создать платеж:

```bash
curl -s -X POST http://localhost:8001/api/v1/payments \
  -H "Content-Type: application/json" \
  -H "X-API-Key: super-secret-api-key" \
  -H "Idempotency-Key: smoke-1" \
  -d '{
    "amount": 100.00,
    "currency": "RUB",
    "description": "smoke test",
    "metadata": {"test": true},
    "webhook_url": "https://webhook.site/your-id"
  }'
```

3. Проверить, что `status` стал `succeeded` или `failed` (после задержки 2-5 сек):

```bash
curl -s -X GET http://localhost:8001/api/v1/payments/<payment_id> \
  -H "X-API-Key: super-secret-api-key"
```

4. Повторить `POST` с тем же `Idempotency-Key: smoke-1` и убедиться, что возвращается тот же `payment_id` (проверка идемпотентности).

## Troubleshooting

<a id="clean-reset"></a>

### Чистая переустановка

Удаляет volumes (в том числе БД). Используйте, если менялись `rabbitmq/definitions.json`, креды RabbitMQ или нужен гарантированно чистый брокер:

```bash
docker compose down -v --remove-orphans
docker compose up --build -d
```

### Типичные проблемы

- `ACCESS_REFUSED` при подключении к RabbitMQ: см. [Чистая переустановка](#clean-reset).
- `PRECONDITION_FAILED` по очереди: проверьте, что topology загружена из `rabbitmq/definitions.json`, затем перезапустите с удалением volume.
- `payment.status` долго остается `pending`: проверьте `docker compose ps` и логи `consumer`/`outbox_publisher`.
- `422` на `POST /payments`: убедитесь, что переданы заголовки `X-API-Key`, `Idempotency-Key` и JSON body.
