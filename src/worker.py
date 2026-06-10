import asyncio

from app.messaging.broker import broker
from app.messaging.consumer import process_payment  # noqa: F401
from app.messaging.startup import retry_async


async def main() -> None:
    # Запускаем only-consumer процесс: FastStream сам поднимет подписчиков.
    await retry_async(broker.start)
    try:
        await asyncio.Event().wait()
    finally:
        await broker.close()


if __name__ == "__main__":
    asyncio.run(main())
