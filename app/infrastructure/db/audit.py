"""Write audit records in the same transaction as the change."""

from contextvars import ContextVar

from app.infrastructure.db.models import AuditEvent

telegram_actor: ContextVar[tuple[int | None, int | None] | None] = ContextVar("telegram_actor", default=None)


def record(db, actor_id, action, target_id, *, source="web", **details):
    db.add(AuditEvent(actor_id=actor_id, action=action, source=source, target_id=target_id, details=details))


def record_telegram(db, action, target_id, **details):
    actor = telegram_actor.get()
    if actor is not None:
        worker_id, chat_id = actor
        if worker_id is None:
            details["admin_chat_id"] = chat_id
        record(db, worker_id, action, target_id, source="telegram", **details)
