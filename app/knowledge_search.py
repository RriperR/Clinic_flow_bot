"""Find relevant article and PDF passages for the PWA assistant."""

import re
from heapq import nlargest

from sqlalchemy import select

from app.application.knowledge_base.dto import KnowledgeContentItem
from app.application.knowledge_base.use_case import KnowledgeBaseService
from app.infrastructure.db import repositories
from app.infrastructure.db.models import ArticleFile, KnowledgeItem, KnowledgeManipulation, KnowledgeSection


def terms(query):
    return set(re.findall(r"\w{3,}", query.casefold())) or {query.strip().casefold()}


def score(words, text):
    lowered = text.casefold()
    return sum(word in lowered for word in words)


def passages(text, words):
    for start in range(0, len(text), 1400):
        part = text[start : start + 1600]
        yield score(words, part), start, part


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
    words = terms(query)
    matches = {}

    def add(article, text):
        points, _, fragment = max(passages(text, words), key=lambda x: x[0], default=(0, 0, ""))
        points += 3 * score(words, article.title)
        if points > matches.get(article.id, (0,))[0]:
            start = max(
                0, min((fragment.casefold().find(w) for w in words if w in fragment.casefold()), default=0) - 80
            )
            matches[article.id] = (
                points,
                dict(id=article.id, title=article.title, excerpt=fragment[start : start + 400]),
            )

    rows = await db.execute(
        active_articles()
        .add_columns(KnowledgeItem)
        .outerjoin(KnowledgeItem, KnowledgeItem.manipulation_id == KnowledgeManipulation.id)
        .order_by(KnowledgeManipulation.id, KnowledgeItem.position)
    )
    for article, item in rows:
        add(article, " ".join(filter(None, [item.title, item.text, item.extra])) if item else "")
    async for article, _, text in await db.stream(pdfs()):
        add(article, text)
    return [entry for _, entry in sorted(matches.values(), key=lambda m: -m[0])[:5]]


class Library(KnowledgeBaseService):
    def __init__(self, query):
        super().__init__(repositories.SqlAlchemyKnowledgeBaseRepository())
        self.sources = {}
        self.words = terms(query)

    async def get_manipulation_content(self, manipulation_id: int):
        article = await self.get_manipulation(manipulation_id)
        if not article or not await self.get_section(article.section_id):
            raise ValueError("Статья недоступна")
        content = await super().get_manipulation_content(manipulation_id)
        best = []
        async with repositories.async_session() as db:
            async for _, name, text in await db.stream(pdfs().where(ArticleFile.article_id == manipulation_id)):
                candidates = ((points, name, start, part) for points, start, part in passages(text, self.words))
                best = nlargest(6, [*best, *candidates], key=lambda part: part[0])
        for _, name, _, fragment in sorted(best, key=lambda part: part[1:3]):
            content.items.append(KnowledgeContentItem(f"PDF · {name}", None, fragment, None))
        if any(i.title or i.text or i.extra for i in content.items):
            self.sources[article.id] = article.title
        return content
