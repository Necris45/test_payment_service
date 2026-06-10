from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.messaging.broker import broker
from app.models.outbox import OutboxStatus
from app.repositories.outbox import OutboxRepository


async def flush_outbox(session: AsyncSession) -> int:
    repo = OutboxRepository(session)
    pending = await repo.list_pending()
    sent_count = 0

    for event in pending:
        try:
            await broker.publish(
                message=event.payload,
                routing_key=event.routing_key,
                exchange="payments.exchange",
            )
            event.status = OutboxStatus.sent
            event.published_at = datetime.now(timezone.utc)
            event.attempts += 1
            sent_count += 1
        except Exception as exc:  # noqa: BLE001
            event.attempts += 1
            event.error = str(exc)
            if event.attempts >= 3:
                event.status = OutboxStatus.failed
                try:
                    await broker.publish(
                        message={
                            "outbox_id": str(event.id),
                            "routing_key": event.routing_key,
                            "attempts": event.attempts,
                            "error": event.error,
                        },
                        routing_key="outbox.dlq",
                        exchange="outbox.dlx",
                    )
                except Exception as dlq_exc:  # noqa: BLE001
                    event.error = f"{event.error}; dlq_publish_error={dlq_exc}"

    await session.commit()
    return sent_count
