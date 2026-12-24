"""Verify restored attachment references without printing file names."""

import asyncio

from sqlalchemy import select, union_all

from app import attachments
from app.infrastructure.db.models import ArticleFile, async_session, MovePhotos, Worker


async def check():
    total = missing = 0
    keys = union_all(
        select(ArticleFile.id),
        select(MovePhotos.before_key),
        select(MovePhotos.after_key),
        select(Worker.avatar_key).where(Worker.avatar_key.is_not(None)),
    )
    async with async_session() as db:
        async for key in await db.stream_scalars(keys):
            total += 1
            if not await attachments.storage.exists(key):
                missing += 1
    print(f"Attachments: {total}, missing: {missing}")
    return int(bool(missing))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(check()))
