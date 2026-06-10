import asyncio

import aiohttp


async def send_webhook_with_retry(url: str, payload: dict, attempts: int = 3) -> None:
    last_error = None
    for try_num in range(1, attempts + 1):
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(url, json=payload, timeout=5) as response:
                    if 200 <= response.status < 300:
                        return
                    raise RuntimeError(f"Webhook response status {response.status}")
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if try_num == attempts:
                break
            await asyncio.sleep(2 ** (try_num - 1))
    raise RuntimeError(f"Webhook failed after {attempts} attempts: {last_error}") from last_error
