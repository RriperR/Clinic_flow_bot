"""Find relevant article and PDF passages for the PWA assistant."""

from sqlalchemy import select

from app.application.knowledge_base import search as ranking
from app.infrastructure.db import repositories
from app.infrastructure.db.models import ArticleFile, KnowledgeItem, KnowledgeManipulation, KnowledgeSection


def active_articles():
    return (
        select(KnowledgeManipulation)
        .join(KnowledgeSection, KnowledgeSection.id == KnowledgeManipulation.section_id)
        .where(KnowledgeSection.is_active.is_(True), KnowledgeManipulation.is_active.is_(True))
    )


def pdfs():
    return (
        active_articles()
        .add_columns(ArticleFile.name, ArticleFile.pdf_text)
        .join(ArticleFile, ArticleFile.article_id == KnowledgeManipulation.id)
        .where(ArticleFile.pdf_text != "")
        .execution_options(yield_per=1)
    )


async def search(db, query):
    rows = await db.execute(
        active_articles()
        .add_columns(KnowledgeItem)
        .outerjoin(KnowledgeItem, KnowledgeItem.manipulation_id == KnowledgeManipulation.id)
        .order_by(KnowledgeManipulation.id, KnowledgeItem.position)
    )
    return await ranking.search(rows, await db.stream(pdfs()), query)


async def documents(article_id):
    async with repositories.async_session() as db:
        async for row in await db.stream(pdfs().where(ArticleFile.article_id == article_id)):
            yield row


def library(query):
    return ranking.Library(query, repositories.SqlAlchemyKnowledgeBaseRepository(), documents)
