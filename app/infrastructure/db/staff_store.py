from sqlalchemy import delete, select

from app.application import errors
from app.domain.workers.jobs import InvalidJobError
from app.domain.workers.roles import ASSISTANT_POSITIONS, MAIN_BRANCH, Position
from app.infrastructure.db.access import access, is_admin
from app.infrastructure.db.auth import lock_phone
from app.infrastructure.db.models import (
    Account,
    Appointment,
    Branch,
    Cabinet,
    LoginCode,
    LoginIdentity,
    PasskeyChallenge,
    ScheduleIssue,
    Shift,
    SterilizationRoom,
    WebSession,
    Worker,
)
from app.infrastructure.db.positions import JobConflictError, positions, roster, save_jobs
from app.infrastructure.db.reports import personal_report, report_details
from app.infrastructure.db.shift_queries import employee_shifts, participants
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

    async def doctor_slots(self, worker_id, start, end):
        stmt = employee_shifts(worker_id, doctor=True).where(Shift.from_schedule, Shift.date.between(start, end))
        return (await self.session.execute(stmt.with_only_columns(Shift.date, Shift.type).distinct())).all()

    async def report(self, worker_id):
        return await personal_report(self.session, worker_id)

    async def details(self, worker_id, start, end, doctor=False):
        return await report_details(self.session, worker_id, start, end, doctor)

    async def lock_phone(self, phone):
        return await lock_phone(self.session, phone)

    async def lock_worker(self, worker_id):
        return await self.session.get(Worker, worker_id, with_for_update=True, populate_existing=True)

    async def workers(self, include_archived=False):
        stmt = select(Worker).order_by(Worker.full_name)
        return await self.session.scalars(stmt if include_archived else stmt.where(Worker.active_employee))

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

    async def scheduled(self, day):
        stmt = (
            select(Shift, Branch.name, Cabinet.name)
            .outerjoin(Branch, Branch.id == Shift.branch_id)
            .outerjoin(SterilizationRoom, SterilizationRoom.cabinet_id == Shift.cabinet_id)
            .outerjoin(Cabinet, Cabinet.id == SterilizationRoom.cabinet_id)
            .where(Shift.from_schedule, Shift.date == day)
            .order_by(Shift.type.desc(), Shift.branch_id, Shift.id)
        )
        return (await self.session.execute(stmt)).all()

    async def plan(self, worker_id, today, roles):
        stmt = employee_shifts(
            worker_id,
            actual=True,
            doctor=Position.DOCTOR in roles,
            planned=bool(set(roles).intersection(ASSISTANT_POSITIONS)),
        )
        stmt = stmt.where(Shift.date >= today).order_by(Shift.date, Shift.type.desc(), Shift.id).limit(10)
        shifts = (await self.session.scalars(stmt)).all()
        if not shifts:
            return [], {}, []
        people = await self.session.execute(
            select(Worker.id, Worker.full_name, Worker.avatar_key, Worker.is_active).where(
                Worker.id.in_(participants(shifts))
            )
        )
        return people.all(), await rooms(self.session, active=False), shifts
