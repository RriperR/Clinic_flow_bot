"""Verify restored attachment references without printing file names."""

import asyncio
from pathlib import Path

from sqlalchemy import select

from app.infrastructure.db.models import ArticleFile, async_session


async def check():
    async with async_session() as db:
        keys = list(await db.scalars(select(ArticleFile.id)))
    missing = sum(not (Path("uploads") / key).is_file() for key in keys)
    print(f"Attachments: {len(keys)}, missing: {missing}")
    return int(bool(missing))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(check()))
