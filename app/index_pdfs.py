"""One-time index of PDF attachments uploaded before migration 0017."""

import asyncio

from sqlalchemy import select, update

from app.infrastructure.db.models import ArticleFile, async_session
from app.pdf_reader import index


async def run():
    pending = (ArticleFile.mime == "application/pdf", ArticleFile.pdf_text.is_(None))
    async with async_session() as db:
        keys = list(await db.scalars(select(ArticleFile.id).where(*pending)))
    indexed = 0
    for key in keys:
        text = await index(key)
        async with async_session.begin() as db:
            await db.execute(update(ArticleFile).where(ArticleFile.id == key, *pending).values(pdf_text=text))
        indexed += bool(text)
    print(f"PDFs checked: {len(keys)}, with text: {indexed}")


if __name__ == "__main__":
    asyncio.run(run())
