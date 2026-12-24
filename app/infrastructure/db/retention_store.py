from datetime import UTC

from sqlalchemy import delete, select

from app.infrastructure.db.models import (
    ArticleFile,
    AuditEvent,
    ExpiredMoveFile,
    InstrumentMove,
    MovePhotos,
    Worker,
)


class SqlRetentionStore:
    def __init__(self, sessions):
        self.sessions = sessions

    async def expire_audit(self, cutoff):
        async with self.sessions.begin() as db:
            await db.execute(delete(AuditEvent).where(AuditEvent.created < cutoff.astimezone(UTC)))

    async def expire_batch(self, cutoff):
        async with self.sessions.begin() as db:
            rows = (
                await db.execute(
                    select(MovePhotos, InstrumentMove)
                    .join(InstrumentMove)
                    .where(InstrumentMove.moved_at < cutoff.replace(tzinfo=None))
                    .order_by(MovePhotos.move_id)
                    .limit(100)
                    .with_for_update()
                )
            ).all()
            if not rows:
                return False
            for photos, move in rows:
                if move.worker_id is None:
                    move.worker_id = photos.worker_id
                await db.delete(photos)
            for key in {k for photos, _ in rows for k in (photos.before_key, photos.after_key)}:
                await db.merge(ExpiredMoveFile(key=key))
            return True

    async def pending(self, cursor):
        async with self.sessions() as db:
            keys = list(
                await db.scalars(
                    select(ExpiredMoveFile.key)
                    .where(ExpiredMoveFile.key > cursor)
                    .order_by(ExpiredMoveFile.key)
                    .limit(100)
                )
            )
            if not keys:
                return [], set()
            protected = set()
            for column in (Worker.avatar_key, ArticleFile.id, MovePhotos.before_key, MovePhotos.after_key):
                protected.update(await db.scalars(select(column).where(column.in_(keys))))
            return keys, protected

    async def complete(self, completed):
        async with self.sessions.begin() as db:
            await db.execute(delete(ExpiredMoveFile).where(ExpiredMoveFile.key.in_(completed)))
