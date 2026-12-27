from sqlalchemy import delete, select, text

from app.domain.shifts.matching import match_schedule
from app.domain.shifts.value_objects import future_slot
from app.domain.workers.jobs import validated_jobs
from app.domain.workers.roles import ASSISTANT_POSITIONS, MAIN_BRANCH
from app.infrastructure.db.models import Appointment, Cabinet, CabinetAlias, ScheduleIssue, SheetAlias, Worker
from app.infrastructure.db.sterilization import schedule_rooms
from app.text_utils import name_key as key


class JobConflictError(Exception):
    """An appointment changed or another employee owns its alias."""


async def positions(db, worker_id):
    return sorted(
        await db.scalars(
            select(Appointment.role)
            .distinct()
            .where(Appointment.active, Appointment.worker_id == worker_id, Appointment.branch_id == MAIN_BRANCH)
        )
    )


async def roster(db):
    return (
        await db.execute(
            select(Appointment, SheetAlias, Worker)
            .join(Worker, Worker.id == Appointment.worker_id)
            .outerjoin(SheetAlias, SheetAlias.appointment_id == Appointment.id)
            .where(Appointment.branch_id == MAIN_BRANCH, Appointment.active.is_(True))
            .order_by(Appointment.id)
        )
    ).all()


async def save_jobs(db, worker_id, roles, jobs):
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(4819023)"))
    current = {
        a.id: a
        for a in await db.scalars(
            select(Appointment).where(
                Appointment.worker_id == worker_id, Appointment.branch_id == MAIN_BRANCH, Appointment.active.is_(True)
            )
        )
    }
    if jobs is None:
        # Promotion changes permissions, not the appointment referenced by the schedule.
        assistant_role = next((role for role in ASSISTANT_POSITIONS if role in roles), None)
        if assistant_role:
            for a in current.values():
                if a.role in ASSISTANT_POSITIONS:
                    a.role = assistant_role
        for a in current.values():
            if a.role not in roles:
                a.active = False
        for role in roles - {a.role for a in current.values()}:
            db.add(Appointment(worker_id=worker_id, branch_id=MAIN_BRANCH, role=role, speciality=""))
        return
    aliases = {a.key: a for a in await db.scalars(select(SheetAlias))}
    for j, label, spec in validated_jobs(roles, jobs):
        if j.id is None:
            a = Appointment(worker_id=worker_id, branch_id=MAIN_BRANCH, role=j.role, speciality=spec)
            db.add(a)
            await db.flush()
        else:
            a = current.pop(j.id, None)
            if not a or a.role != j.role:
                raise JobConflictError()
            a.speciality = spec
        existing = await db.get(SheetAlias, a.id)
        if not label:
            if existing:
                await db.delete(existing)
            continue
        taken = aliases.get(key(label))
        if taken and taken.appointment_id != a.id:
            owner = await db.get(Appointment, taken.appointment_id)
            if owner.worker_id == worker_id and not owner.active:
                await db.delete(taken)
                await db.flush()
            else:
                raise JobConflictError("Имя в расписании занято")
        alias = existing or SheetAlias(appointment_id=a.id)
        alias.label, alias.key = label, key(label)
        aliases[alias.key] = alias
        db.add(alias)
    for a in current.values():
        a.active = False


async def resolve_schedule(db, records, now):
    eligible = [r for r in records if future_slot(r.date, r.type, now)]
    if not eligible:
        return [], set()
    aliases = {alias.key: (a, w) for a, alias, w in await roster(db) if alias and w.is_active}
    await db.execute(delete(ScheduleIssue).where(ScheduleIssue.day.in_({r.date for r in eligible})))
    room_ids = await schedule_rooms(db) if any(r.sterilization for r in eligible) else {}
    branches = dict((await db.execute(select(Cabinet.id, Cabinet.branch_id).where(Cabinet.is_active.is_(True)))).all())
    ordinary = {a.key: a for a in await db.scalars(select(CabinetAlias))}
    resolved, issues = match_schedule(eligible, aliases, room_ids, branches, ordinary)
    db.add_all(ScheduleIssue(day=day, message=message) for day, message in issues)
    return resolved, {day for day, _ in issues}
