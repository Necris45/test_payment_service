import asyncio

from app.db.session import SessionLocal
from app.messaging.broker import broker
from app.messaging.publisher import flush_outbox
from app.messaging.startup import retry_async


async def outbox_loop() -> None:
    while True:
        try:
            async with SessionLocal() as session:
                await flush_outbox(session)
        except Exception:  # noqa: BLE001
            # Не завершаем процесс из-за временных ошибок БД/сети.
            await asyncio.sleep(1)
        await asyncio.sleep(1)


async def main() -> None:
    # Отдельный процесс, который только публикует события из outbox в RabbitMQ.
    await retry_async(broker.connect)
    try:
        await outbox_loop()
    finally:
        await broker.close()


if __name__ == "__main__":
    asyncio.run(main())

