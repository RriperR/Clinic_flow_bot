"""Find relevant article and PDF passages for the PWA assistant."""

import re
from heapq import nlargest

from app.application.knowledge_base.dto import KnowledgeContentItem
from app.application.knowledge_base.use_case import KnowledgeBaseService


def terms(query):
    return set(re.findall(r"\w{3,}", query.casefold())) or {query.strip().casefold()}


def score(words, text):
    lowered = text.casefold()
    return sum(word in lowered for word in words)


def passages(text, words):
    for start in range(0, len(text), 1400):
        part = text[start : start + 1600]
        yield score(words, part), start, part


async def search(rows, documents, query):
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

    for article, item in rows:
        add(article, " ".join(filter(None, [item.title, item.text, item.extra])) if item else "")
    async for article, _, text in documents:
        add(article, text)
    return [entry for _, entry in sorted(matches.values(), key=lambda m: -m[0])[:5]]


class Library(KnowledgeBaseService):
    def __init__(self, query, repository, documents):
        super().__init__(repository)
        self.documents = documents
        self.sources = {}
        self.words = terms(query)

    async def get_manipulation_content(self, manipulation_id: int):
        article = await self.get_manipulation(manipulation_id)
        if not article or not await self.get_section(article.section_id):
            raise ValueError("Статья недоступна")
        content = await super().get_manipulation_content(manipulation_id)
        best = []
        async for _, name, text in self.documents(manipulation_id):
            candidates = ((points, name, start, part) for points, start, part in passages(text, self.words))
            best = nlargest(6, [*best, *candidates], key=lambda part: part[0])
        for _, name, _, fragment in sorted(best, key=lambda part: part[1:3]):
            content.items.append(KnowledgeContentItem(f"PDF · {name}", None, fragment, None))
        if any(i.title or i.text or i.extra for i in content.items):
            self.sources[article.id] = article.title
        return content
