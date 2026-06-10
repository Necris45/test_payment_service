import asyncio


async def retry_async(coro_factory, attempts: int | None = None, delay_seconds: float = 1.0) -> None:
    if attempts is not None and attempts < 1:
        raise ValueError("attempts must be >= 1 or None")

    last_exc: Exception | None = None
    attempt = 1
    while True:
        try:
            await coro_factory()
            return
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempts is not None and attempt >= attempts:
                break
            await asyncio.sleep(delay_seconds)
            attempt += 1
    if last_exc is not None:
        raise last_exc
