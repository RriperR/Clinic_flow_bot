"""Verify restored attachment references without printing file names."""

import asyncio

from sqlalchemy import inspect, select, union_all

from app import attachments
from app.infrastructure.db.models import ArticleFile, async_session, MovePhotos


def references(conn):
    # A backup can be restored before upgrading a legacy binary-photo table.
    schema = inspect(conn)
    queries = []
    if schema.has_table("article_files"):
        queries.append(select(ArticleFile.id))
    if schema.has_table("move_photos"):
        columns = {col["name"] for col in schema.get_columns("move_photos")}
        if "before_key" in columns:
            queries.extend([select(MovePhotos.before_key), select(MovePhotos.after_key)])
    return queries


async def check():
    total = missing = 0
    async with async_session() as db:
        conn = await db.connection()
        queries = await conn.run_sync(references)
        if queries:
            async for key in await db.stream_scalars(union_all(*queries)):
                total += 1
                if not await attachments.storage.exists(key):
                    missing += 1
    print(f"Attachments: {total}, missing: {missing}")
    return int(bool(missing))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(check()))
