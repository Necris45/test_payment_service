import asyncio

from app.messaging.broker import broker
from app.messaging.outbox_redrive_consumer import redrive_outbox_event  # noqa: F401
from app.messaging.startup import retry_async


async def main() -> None:
    # Отдельный процесс: читает outbox.dlq и возвращает события в outbox(pending).
    await retry_async(broker.start)
    try:
        await asyncio.Event().wait()
    finally:
        await broker.close()


if __name__ == "__main__":
    asyncio.run(main())
