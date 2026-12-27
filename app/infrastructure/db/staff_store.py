from sqlalchemy import delete, select

from app.application import errors
from app.domain.workers.jobs import InvalidJobError
from app.domain.workers.roles import MAIN_BRANCH
from app.infrastructure.db.access import access, is_admin
from app.infrastructure.db.auth import lock_phone
from app.infrastructure.db.models import (
    Account,
    Appointment,
    LoginCode,
    LoginIdentity,
    PasskeyChallenge,
    ScheduleIssue,
    Shift,
    WebSession,
    Worker,
)
from app.infrastructure.db.positions import JobConflictError, positions, roster, save_jobs
from app.infrastructure.db.reports import report_details, reports_for_staff
from app.infrastructure.db.sterilization import rooms
from app.infrastructure.db.store import SqlStore


class SqlStaffStore(SqlStore):
    async def access(self, actor):
        return await access(self.session, actor)

    async def admin(self, worker):
        return await is_admin(self.session, worker)

    async def positions(self, worker_id):
        return await positions(self.session, worker_id)

    async def roster(self):
        return await roster(self.session)

    async def reports(self):
        return await reports_for_staff(self.session)

    async def details(self, worker_id, start, end, doctor=False):
        return await report_details(self.session, worker_id, start, end, doctor)

    async def lock_phone(self, phone):
        return await lock_phone(self.session, phone)

    async def lock_worker(self, worker_id):
        return await self.session.get(Worker, worker_id, with_for_update=True)

    async def workers(self):
        return await self.session.scalars(select(Worker).where(Worker.active_employee).order_by(Worker.full_name))

    async def phones(self):
        return await self.session.execute(select(Worker.id, Worker.phone))

    async def active(self, worker_id):
        return await self.session.scalar(select(Worker.id).where(Worker.id == worker_id, Worker.active_employee))

    async def issues(self, today):
        return await self.session.scalars(
            select(ScheduleIssue).where(ScheduleIssue.day >= today).order_by(ScheduleIssue.day)
        )

    def new_worker(self):
        worker = Worker(is_active=True)
        self.session.add(worker)
        return worker

    async def roles_by_worker(self):
        by_worker = {}
        for item in await self.session.execute(
            select(Appointment.worker_id, Appointment.role)
            .where(Appointment.branch_id == MAIN_BRANCH, Appointment.active)
            .distinct()
        ):
            by_worker.setdefault(item.worker_id, []).append(item.role)
        return by_worker

    async def reset(self, worker_id):
        await self.session.execute(delete(LoginCode).where(LoginCode.worker_id == worker_id))
        account = await self.session.scalar(select(Account).where(Account.worker_id == worker_id))
        if account:
            account.key_offer_seen = False
            linked = select(LoginIdentity.id).where(LoginIdentity.account_id == account.id)
            sessions = select(WebSession.digest).where(WebSession.identity_id.in_(linked))
            await self.session.execute(delete(PasskeyChallenge).where(PasskeyChallenge.session_digest.in_(sessions)))
            await self.session.execute(delete(WebSession).where(WebSession.identity_id.in_(linked)))
            await self.session.execute(
                delete(LoginIdentity).where(LoginIdentity.account_id == account.id, LoginIdentity.provider == "passkey")
            )

    async def save_jobs(self, worker_id, roles, jobs):
        try:
            await save_jobs(self.session, worker_id, roles, jobs)
        except InvalidJobError as exc:
            raise errors.InvalidInputError(str(exc)) from exc
        except JobConflictError as exc:
            raise errors.ConflictError(str(exc)) from exc

    async def plan(self, worker_id, today, assigned_only):
        stmt = select(Shift).where(Shift.date >= today).order_by(Shift.date, Shift.type.desc(), Shift.id)
        if assigned_only:
            stmt = stmt.where(Shift.assistant_id == worker_id).limit(10)
        people = (
            await self.session.execute(select(Worker.id, Worker.full_name, Worker.avatar_key, Worker.is_active))
        ).all()
        return people, await rooms(self.session, active=False), await self.session.scalars(stmt)
