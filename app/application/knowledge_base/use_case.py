from __future__ import annotations

from collections.abc import Sequence

from app.application.knowledge_base.dto import KnowledgeContentItem, KnowledgeManipulationContent
from app.domain.entities import KnowledgeManipulation, KnowledgeSection
from app.domain.repositories import KnowledgeBaseRepository


class KnowledgeBaseService:
    def __init__(self, repository: KnowledgeBaseRepository):
        self.repository = repository

    async def list_sections(self) -> Sequence[KnowledgeSection]:
        return await self.repository.list_sections()

    async def get_section(self, section_id: int) -> KnowledgeSection | None:
        return await self.repository.get_section(section_id)

    async def list_manipulations(self, section_id: int) -> Sequence[KnowledgeManipulation]:
        return await self.repository.list_manipulations(section_id)

    async def get_manipulation(self, manipulation_id: int) -> KnowledgeManipulation | None:
        return await self.repository.get_manipulation(manipulation_id)

    async def get_manipulation_content(self, manipulation_id: int) -> KnowledgeManipulationContent:
        items = await self.repository.list_items(manipulation_id)
        return KnowledgeManipulationContent(
            items=[
                KnowledgeContentItem(
                    title=item.title,
                    item_number=item.item_number,
                    text=item.text,
                    extra=item.extra,
                )
                for item in items
            ]
        )
