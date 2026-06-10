from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.outbox import OutboxRepository
from app.repositories.payments import PaymentRepository
from app.schemas.payment import PaymentCreate


class PaymentService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.payments = PaymentRepository(session)
        self.outbox = OutboxRepository(session)

    async def create_payment(self, payload: PaymentCreate, idempotency_key: str):
        existing = await self.payments.get_by_idempotency_key(idempotency_key)
        if existing:
            return existing

        try:
            payment = await self.payments.create(
                amount=payload.amount,
                currency=payload.currency,
                description=payload.description,
                metadata_json=payload.metadata,
                idempotency_key=idempotency_key,
                webhook_url=str(payload.webhook_url),
            )
            await self.outbox.create(
                event_type="payment.created",
                routing_key="payments.new",
                payload={"payment_id": str(payment.id), "retry_count": 0},
            )
            await self.session.commit()
            return payment
        except IntegrityError:
            # Защита от гонки: параллельные запросы с одним idempotency key.
            await self.session.rollback()
            existing_after_race = await self.payments.get_by_idempotency_key(idempotency_key)
            if existing_after_race:
                return existing_after_race
            raise
