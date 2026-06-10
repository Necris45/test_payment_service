from uuid import UUID

from faststream.rabbit import RabbitQueue

from app.db.session import SessionLocal
from app.messaging.broker import broker
from app.models.outbox import OutboxStatus
from app.repositories.outbox import OutboxRepository


outbox_dlq_queue = RabbitQueue(name="outbox.dlq", durable=True)


@broker.subscriber(outbox_dlq_queue)
async def redrive_outbox_event(event: dict) -> None:
    outbox_id_raw = event.get("outbox_id")
    if not outbox_id_raw:
        return

    try:
        outbox_id = UUID(outbox_id_raw)
    except ValueError:
        return

    async with SessionLocal() as session:
        repo = OutboxRepository(session)
        outbox_event = await repo.get_by_id(outbox_id)
        if outbox_event is None:
            return

        # Re-drive из DLQ: возвращаем событие в pending для повторной публикации outbox_worker.
        outbox_event.status = OutboxStatus.pending
        outbox_event.error = None
        outbox_event.attempts = 0
        await session.commit()
