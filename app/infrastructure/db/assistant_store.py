from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.infrastructure.db.models import AssistantTurn, KnowledgeGap, KnowledgeManipulation
from app.infrastructure.db.search import active_articles, search
from app.infrastructure.db.store import SqlStore


def recent(worker_id, chat_id):
    return (
        select(AssistantTurn)
        .where(AssistantTurn.worker_id == worker_id, AssistantTurn.chat_id == chat_id)
        .order_by(AssistantTurn.id.desc())
    )


class SqlAssistantStore(SqlStore):
    async def chats(self, worker_id):
        groups = (
            select(func.min(AssistantTurn.id).label("first_id"), func.max(AssistantTurn.id).label("last_id"))
            .where(AssistantTurn.worker_id == worker_id)
            .group_by(AssistantTurn.chat_id)
            .subquery()
        )
        return await self.session.execute(
            select(AssistantTurn.chat_id, AssistantTurn.question)
            .join(groups, groups.c.first_id == AssistantTurn.id)
            .where(AssistantTurn.worker_id == worker_id)
            .order_by(groups.c.last_id.desc())
        )

    async def has_chat(self, worker_id, chat_id, lock=False):
        stmt = recent(worker_id, chat_id).with_only_columns(AssistantTurn.id).limit(1)
        return await self.session.scalar(stmt.with_for_update() if lock else stmt) is not None

    async def recent_turns(self, worker_id, chat_id, limit):
        return list(await self.session.scalars(recent(worker_id, chat_id).limit(limit)))

    async def active(self, ids):
        return set(
            await self.session.scalars(
                active_articles().with_only_columns(KnowledgeManipulation.id).where(KnowledgeManipulation.id.in_(ids))
            )
        )

    async def clear(self, worker_id, chat_id):
        await self.session.execute(
            delete(AssistantTurn).where(AssistantTurn.worker_id == worker_id, AssistantTurn.chat_id == chat_id)
        )

    async def gaps(self):
        return await self.session.scalars(
            select(KnowledgeGap).order_by(KnowledgeGap.count.desc(), KnowledgeGap.question).limit(100)
        )

    async def resolve(self, gap_id):
        await self.session.execute(delete(KnowledgeGap).where(KnowledgeGap.id == gap_id))

    async def gap(self, question, fingerprint):
        insert = pg_insert if self.session.get_bind().dialect.name == "postgresql" else sqlite_insert
        stmt = insert(KnowledgeGap).values(question=question, fingerprint=fingerprint, count=1)
        await self.session.execute(
            stmt.on_conflict_do_update(index_elements=["fingerprint"], set_={"count": KnowledgeGap.count + 1})
        )

    async def search(self, query):
        return await search(self.session, query)

    async def remember(self, worker_id, chat_id, question, answer, sources, unanswered):
        self.session.add(
            AssistantTurn(
                worker_id=worker_id, chat_id=chat_id, question=question, answer=answer or "",
                sources=sources, unanswered=unanswered,
            )
        )
