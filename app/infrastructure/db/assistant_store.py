from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.infrastructure.db.models import AssistantTurn, KnowledgeGap, KnowledgeManipulation
from app.infrastructure.db.search import active_articles, search
from app.infrastructure.db.store import SqlStore


def recent(worker_id):
    return select(AssistantTurn).where(AssistantTurn.worker_id == worker_id).order_by(AssistantTurn.id.desc())


class SqlAssistantStore(SqlStore):
    async def recent_turns(self, worker_id, limit):
        return list(await self.session.scalars(recent(worker_id).limit(limit)))

    async def active(self, ids):
        return set(
            await self.session.scalars(
                active_articles().with_only_columns(KnowledgeManipulation.id).where(KnowledgeManipulation.id.in_(ids))
            )
        )

    async def clear(self, worker_id):
        await self.session.execute(delete(AssistantTurn).where(AssistantTurn.worker_id == worker_id))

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

    async def remember(self, worker_id, question, answer, sources, limit):
        self.session.add(AssistantTurn(worker_id=worker_id, question=question, answer=answer, sources=sources))
        await self.session.flush()
        older = recent(worker_id).with_only_columns(AssistantTurn.id).offset(limit)
        await self.session.execute(
            delete(AssistantTurn).where(AssistantTurn.id.in_(older)).execution_options(synchronize_session=False)
        )
