"""Run under the nightly backup lock. Do not remove the movements themselves."""

import asyncio
from datetime import datetime, UTC
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select

from app import attachments
from app.infrastructure.db.models import (
    ArticleFile,
    async_session,
    AuditEvent,
    ExpiredMoveFile,
    InstrumentMove,
    MovePhotos,
    Worker,
)

MOSCOW = ZoneInfo("Europe/Moscow")


def year_ago(now):
    try:
        return now.replace(year=now.year - 1)
    except ValueError:
        return now.replace(year=now.year - 1, day=28)


async def expire(now):
    cutoff = year_ago(now.astimezone(MOSCOW))
    async with async_session.begin() as db:
        await db.execute(delete(AuditEvent).where(AuditEvent.created < cutoff.astimezone(UTC)))
    while True:
        async with async_session.begin() as db:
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
                break
            for photos, move in rows:
                if move.worker_id is None:
                    move.worker_id = photos.worker_id
                await db.delete(photos)
            for key in {k for photos, _ in rows for k in (photos.before_key, photos.after_key)}:
                await db.merge(ExpiredMoveFile(key=key))


async def drain():
    # A missing object is already deleted. Storage failures leave the key for the next run.
    cursor = ""
    failed = 0
    while True:
        async with async_session() as db:
            keys = list(
                await db.scalars(
                    select(ExpiredMoveFile.key)
                    .where(ExpiredMoveFile.key > cursor)
                    .order_by(ExpiredMoveFile.key)
                    .limit(100)
                )
            )
            if not keys:
                break
            protected = set()
            for column in (Worker.avatar_key, ArticleFile.id, MovePhotos.before_key, MovePhotos.after_key):
                protected.update(await db.scalars(select(column).where(column.in_(keys))))
        completed = []
        for key in keys:
            try:
                if key not in protected:
                    await attachments.storage.delete(key)
                completed.append(key)
            except Exception:
                failed += 1
        async with async_session.begin() as db:
            await db.execute(delete(ExpiredMoveFile).where(ExpiredMoveFile.key.in_(completed)))
        cursor = keys[-1]
    if failed:
        raise RuntimeError(f"Pending instrument photo deletions: {failed}")


async def run():
    await expire(datetime.now(UTC))
    await drain()


if __name__ == "__main__":
    asyncio.run(run())
