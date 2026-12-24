"""Adapters share the caller's transaction. No nested session checkouts."""

from sqlalchemy.exc import IntegrityError

from app.application.errors import ConflictError
from app.infrastructure.db.audit import record


class SqlStore:
    def __init__(self, session):
        self.session = session

    def audit(self, actor_id, action, target_id, **details):
        record(self.session, actor_id, action, target_id, **details)

    async def commit(self):
        try:
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise ConflictError from exc

    async def release(self):
        await self.session.rollback()

    async def flush(self):
        await self.session.flush()

    async def remove(self, item):
        await self.session.delete(item)
