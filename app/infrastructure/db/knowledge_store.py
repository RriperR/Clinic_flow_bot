from sqlalchemy import select

from app.infrastructure.db.models import ArticleFile, KnowledgeItem, KnowledgeManipulation, KnowledgeSection
from app.infrastructure.db.search import search
from app.infrastructure.db.store import SqlStore


class SqlKnowledgeStore(SqlStore):
    async def article(self, article_id, lock=False):
        return await self.session.get(KnowledgeManipulation, article_id, with_for_update=lock or None)

    async def section(self, section_id, lock=False):
        return await self.session.get(KnowledgeSection, section_id, with_for_update=lock or None)

    async def search(self, query):
        return await search(self.session, query)

    async def file(self, key):
        return await self.session.get(ArticleFile, key)

    async def new_section(self, title):
        section = KnowledgeSection(title=title)
        self.session.add(section)
        await self.session.flush()
        return section

    async def new_article(self, title, section_id):
        article = KnowledgeManipulation(title=title, section_id=section_id)
        self.session.add(article)
        await self.session.flush()
        return article

    def new_item(self, article_id):
        item = KnowledgeItem(manipulation_id=article_id)
        self.session.add(item)
        return item

    def add_file(self, key, article_id, name, mime, pdf_text):
        self.session.add(ArticleFile(id=key, article_id=article_id, name=name, mime=mime, pdf_text=pdf_text))

    async def items(self, article_id):
        return list(
            await self.session.scalars(
                select(KnowledgeItem)
                .where(KnowledgeItem.manipulation_id == article_id)
                .order_by(KnowledgeItem.position, KnowledgeItem.id)
            )
        )

    async def sections(self):
        return await self.session.scalars(
            select(KnowledgeSection)
            .where(KnowledgeSection.is_active.is_(True))
            .order_by(KnowledgeSection.position, KnowledgeSection.id)
        )

    async def articles(self):
        return await self.session.scalars(
            select(KnowledgeManipulation)
            .where(KnowledgeManipulation.is_active.is_(True))
            .order_by(KnowledgeManipulation.position, KnowledgeManipulation.id)
        )

    async def files(self, article_id):
        return await self.session.execute(
            select(ArticleFile, ArticleFile.pdf_text != "").where(ArticleFile.article_id == article_id)
        )

    async def archived(self):
        return await self.session.scalars(
            select(KnowledgeManipulation)
            .join(KnowledgeSection, KnowledgeSection.id == KnowledgeManipulation.section_id)
            .where(KnowledgeSection.is_active.is_(True), KnowledgeManipulation.is_active.is_(False))
            .order_by(KnowledgeManipulation.title)
        )
