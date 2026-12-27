from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from app.infrastructure.db.access import access
from app.infrastructure.db.mappers import to_pair_entity, to_survey_entity
from app.infrastructure.db.models import Answer, Pair, Survey, Worker
from app.infrastructure.db.review_assignments import (
    candidates,
    create_pairs,
    lock_assignments,
    pending_query,
    templates,
)
from app.infrastructure.db.store import SqlStore


class SqlFeedbackStore(SqlStore):
    async def count(self, worker, today):
        # The home screen polls this endpoint. Avoid loading forms or the roster for an empty inbox.
        query = pending_query(worker, today).with_only_columns(func.count(), maintain_column_froms=True)
        count = await self.session.scalar(query)
        return count

    async def assignments(self, worker, today):
        query = pending_query(worker, today).outerjoin(Worker, Worker.id == Pair.object_id)
        rows = await self.session.execute(query.add_columns(Worker.full_name).order_by(Pair.id))
        return rows

    async def lock(self):
        return await lock_assignments(self.session)

    async def surveys(self):
        return list(await self.session.scalars(select(Survey)))

    def template(self, survey_id, title):
        survey = Survey(id=survey_id, speciality=title)
        self.session.add(survey)
        return survey

    async def templates(self):
        return await templates(self.session)

    async def candidates(self, now):
        return await candidates(self.session, now)

    def create_pairs(self, pairs, surveys):
        return create_pairs(self.session, pairs, surveys)

    async def access(self, actor):
        return await access(self.session, actor)

    async def worker(self, worker_id):
        return await self.session.get(Worker, worker_id)

    async def answers(self, worker_id):
        return await self.session.scalars(select(Answer).where(Answer.object_id == worker_id))

    async def journal(self, filters, limit):
        author, recipient = aliased(Worker), aliased(Worker)
        author_name = func.coalesce(author.full_name, Answer.subject)
        recipient_name = func.coalesce(recipient.full_name, Answer.object)
        query = (
            select(Answer, author_name, recipient_name)
            .outerjoin(author, author.id == Answer.subject_id)
            .outerjoin(recipient, recipient.id == Answer.object_id)
        )
        if filters.before is not None:
            query = query.where(Answer.id < filters.before)
        if filters.author_id is not None:
            query = query.where(Answer.subject_id == filters.author_id)
        if filters.recipient_id is not None:
            query = query.where(Answer.object_id == filters.recipient_id)
        if filters.start:
            query = query.where(Answer.survey_date >= filters.start)
        if filters.end:
            query = query.where(Answer.survey_date <= filters.end)
        for column, term in [(author_name, filters.author), (recipient_name, filters.recipient)]:
            if term.strip():
                query = query.where(column.icontains(term.strip(), autoescape=True))
        rows = list(await self.session.execute(query.order_by(Answer.id.desc()).limit(limit)))
        return rows

    async def pending(self, worker, today, pair_id, survey_id):
        query = pending_query(worker, today).where(Pair.id == pair_id, Survey.id == survey_id)
        row = (await self.session.execute(query)).one_or_none()
        return (to_pair_entity(row[0]), to_survey_entity(row[1])) if row else None
