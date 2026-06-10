import asyncio
import random
from datetime import datetime, timezone
from uuid import UUID

from faststream.rabbit import RabbitQueue
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import SessionLocal
from app.messaging.broker import broker
from app.models.payment import PaymentStatus
from app.repositories.payments import PaymentRepository
from app.services.webhook import send_webhook_with_retry


payments_queue = RabbitQueue(
    name="payments.new",
    durable=True,
    arguments={
        "x-dead-letter-exchange": "payments.dlx",
        "x-dead-letter-routing-key": "payments.dlq",
    },
)
MAX_WEBHOOK_RETRIES = 3


def _retry_delay_seconds(next_retry_count: int) -> float:
    # Экспоненциальная задержка между 3 суммарными попытками: 1s, 2s.
    return float(2 ** (next_retry_count - 1))


@broker.subscriber(payments_queue)
async def process_payment(event: dict) -> None:
    payment_id = UUID(event["payment_id"])
    retry_count = int(event.get("retry_count", 0))
    async with SessionLocal() as session:
        await _process_single_payment(session, payment_id, retry_count)


async def _process_single_payment(session: AsyncSession, payment_id: UUID, retry_count: int) -> None:
    repo = PaymentRepository(session)
    payment = await repo.get_by_id(payment_id)
    if payment is None:
        return

    # Платеж эмулируем ровно один раз, повторные заходы делают только webhook retry.
    if payment.processed_at is None:
        await asyncio.sleep(random.uniform(2, 5))
        is_success = random.random() < 0.9
        payment.status = PaymentStatus.succeeded if is_success else PaymentStatus.failed
        payment.processed_at = datetime.now(timezone.utc)
        await session.commit()

    webhook_payload = {
        "payment_id": str(payment.id),
        "status": payment.status.value,
        "processed_at": payment.processed_at.isoformat() if payment.processed_at else None,
    }

    try:
        # Одна попытка отправки на одну доставку сообщения.
        # Повторные попытки (до 3) реализуются через payments.retry.
        await send_webhook_with_retry(payment.webhook_url, webhook_payload, attempts=1)
    except Exception:  # noqa: BLE001
        if retry_count + 1 < MAX_WEBHOOK_RETRIES:
            next_retry_count = retry_count + 1
            await broker.publish(
                message={"payment_id": str(payment.id), "retry_count": next_retry_count},
                routing_key="payments.retry",
                exchange="payments.retry.exchange",
                expiration=_retry_delay_seconds(next_retry_count),
            )
            return
        # Сообщение будет отклонено и попадет в DLQ через x-dead-letter-exchange.
        raise RuntimeError(f"Webhook failed after {MAX_WEBHOOK_RETRIES} attempts for payment {payment.id}")
