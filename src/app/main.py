from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.v1.payments import router as payments_router
from app.core.settings import settings
from app.messaging.broker import broker
from app.messaging.startup import retry_async


@asynccontextmanager
async def lifespan(_: FastAPI):
    await retry_async(broker.connect)
    try:
        yield
    finally:
        await broker.close()


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.include_router(payments_router)
