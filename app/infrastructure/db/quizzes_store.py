from sqlalchemy import select

from app.infrastructure.db.models import Attempt, AuditEvent, Quiz, Worker
from app.infrastructure.db.store import SqlStore


class SqlQuizzesStore(SqlStore):
    async def quiz(self, quiz_id, lock=False):
        return await self.session.get(Quiz, quiz_id, with_for_update=lock or None)

    async def editable_ids(self):
        # A cancelled assignment deletes its attempt. Require positive evidence that
        # the quiz was created unassigned, even after old audit records expire.
        created = select(AuditEvent.target_id).where(
            AuditEvent.action == "quiz.create", AuditEvent.details["recipients"].as_integer() == 0
        )
        assigned = select(AuditEvent.id).where(
            AuditEvent.target_id == Quiz.id, AuditEvent.action.in_(("quiz.assign", "quiz.cancel"))
        )
        attempts = select(Attempt.id).where(Attempt.quiz_id == Quiz.id)
        query = select(Quiz.id).where(Quiz.id.in_(created), ~assigned.exists(), ~attempts.exists())
        return set(await self.session.scalars(query))

    async def recipients(self, workers):
        return await self.session.scalars(select(Worker.id).where(Worker.active_employee, Worker.id.in_(workers)))

    async def new_quiz(self, title, questions, creator_id):
        quiz = Quiz(title=title, questions=questions, creator_id=creator_id)
        self.session.add(quiz)
        await self.session.flush()
        return quiz

    def add_attempt(self, quiz_id, worker_id, answers):
        self.session.add(Attempt(quiz_id=quiz_id, worker_id=worker_id, answers=answers))

    async def existing(self, quiz_id, workers):
        return await self.session.scalar(
            select(Attempt.id).where(Attempt.quiz_id == quiz_id, Attempt.worker_id.in_(workers)).limit(1)
        )

    async def summaries(self, worker_id, pending_only):
        stmt = (
            select(Attempt.id, Quiz.title, Attempt.score, Quiz.questions, Attempt.version)
            .join(Quiz, Quiz.id == Attempt.quiz_id)
            .where(Attempt.worker_id == worker_id)
            .order_by(Attempt.id.desc())
        )
        if pending_only:
            stmt = stmt.where(Attempt.score.is_(None))
        return await self.session.execute(stmt)

    async def attempts(self, worker_id):
        return await self.session.execute(
            select(Attempt, Quiz).join(Quiz).where(Attempt.worker_id == worker_id).order_by(Attempt.id.desc())
        )

    async def results(self):
        return await self.session.execute(
            select(Attempt.id, Attempt.worker_id, Attempt.quiz_id, Attempt.score, Attempt.version, Worker.full_name)
            .join(Worker, Attempt.worker_id == Worker.id)
            .where(Worker.active_employee)
            .order_by(Attempt.id.desc())
        )

    async def quizzes(self):
        return await self.session.scalars(select(Quiz).order_by(Quiz.id.desc()))

    async def pending(self, quiz_id, actor_id):
        return await self.session.scalar(
            select(Attempt.id).where(Attempt.quiz_id == quiz_id, Attempt.worker_id == actor_id, Attempt.score.is_(None))
        )

    async def completed(self, attempt_id):
        return await self.session.scalar(
            select(Attempt)
            .join(Worker)
            .where(Attempt.id == attempt_id, Worker.active_employee, Attempt.score.is_not(None))
        )

    async def own_attempt(self, attempt_id, worker_id):
        return await self.session.scalar(
            select(Attempt).where(Attempt.id == attempt_id, Attempt.worker_id == worker_id).with_for_update()
        )

    async def lock_attempt(self, attempt_id):
        return await self.session.get(Attempt, attempt_id, with_for_update=True)
