from dataclasses import replace

from pydantic import BaseModel, Field
from sqlalchemy import delete, select, text

from app.domain.shifts.value_objects import future_slot
from app.domain.workers.roles import MAIN_BRANCH, Position
from app.infrastructure.db.models import Appointment, Cabinet, CabinetAlias, ScheduleIssue, SheetAlias, Worker
from app.infrastructure.db.sterilization import schedule_rooms
from app.text_utils import name_key as key


class InvalidJobError(ValueError):
    """The submitted positions or aliases are invalid."""


class JobConflictError(Exception):
    """An appointment changed or another employee owns its alias."""


class Job(BaseModel):
    id: int | None = None
    role: Position
    speciality: str = Field(default="", max_length=255)
    alias: str = Field(default="", max_length=80)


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
        # Legacy role-only clients must preserve existing specializations and aliases.
        for a in current.values():
            if a.role not in roles:
                a.active = False
        for role in roles - {a.role for a in current.values()}:
            db.add(Appointment(worker_id=worker_id, branch_id=MAIN_BRANCH, role=role, speciality=""))
        return
    if {j.role for j in jobs} != roles:
        raise InvalidJobError("Проверьте должности")
    aliases = {a.key: a for a in await db.scalars(select(SheetAlias))}
    seen = set()
    for j in jobs:
        label = " ".join(j.alias.split())
        spec = j.speciality.strip()
        if (j.role, key(spec), key(label)) in seen or key(label) in {"n", "-----------"} or label.startswith("#"):
            raise InvalidJobError("Повтор специальности или служебное имя")
        seen.add((j.role, key(spec), key(label)))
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
    resolved = []
    rejected = set()
    room_ids = await schedule_rooms(db) if any(r.sterilization for r in eligible) else {}
    branches = dict((await db.execute(select(Cabinet.id, Cabinet.branch_id).where(Cabinet.is_active.is_(True)))).all())
    ordinary = {a.key: a for a in await db.scalars(select(CabinetAlias))}
    for r in eligible:
        if not r.sterilization and ordinary:
            room = ordinary.get(key(r.cabinet))
            if not room or room.cabinet_id not in branches:
                rejected.add(r.date)
                db.add(ScheduleIssue(day=r.date, message=f"Кабинет · {r.cabinet}"))
                continue
            r = replace(r, cabinet_id=room.cabinet_id, chair_no=room.chair_no, branch_id=branches[room.cabinet_id])
        if r.sterilization:
            cabinet_id = room_ids.get(key(r.cabinet))
            if cabinet_id is None:
                rejected.add(r.date)
                db.add(ScheduleIssue(day=r.date, message=f"Стерилизационная · {r.cabinet or 'нет кабинета'}"))
                continue
            r = replace(
                r,
                cabinet_id=cabinet_id,
                branch_id=branches[cabinet_id],
                doctor_name="Стерилизационная",
                speciality="Стерилизация",
            )
        if r.doctor_alias is None:
            resolved.append(r)
            continue
        doctor, doc = aliases.get(key(r.doctor_alias), (None, None))
        assistant, worker = aliases.get(key(r.assistant_alias), (None, None))
        problem = None
        if not r.sterilization and (not doctor or doctor.role != Position.DOCTOR):
            problem = f"Врач · {r.doctor_alias or 'нет имени'}"
        elif not r.assistant_alias and r.scheduled_assistant_name:
            problem = "Пропущено имя ассистента"
        elif r.assistant_alias and (
            not assistant or assistant.role == Position.DOCTOR or (not r.sterilization and worker.id == doc.id)
        ):
            problem = f"Ассистент · {r.assistant_alias}"
        if problem:
            rejected.add(r.date)
            db.add(ScheduleIssue(day=r.date, message=problem))
            continue
        resolved.append(
            replace(
                r,
                doctor_alias=None,
                assistant_alias=None,
                doctor_position=None if r.sterilization else doctor.id,
                assistant_position=assistant.id if assistant else None,
                doctor_name="Стерилизационная" if r.sterilization else doc.full_name,
                scheduled_assistant_name=worker.full_name if worker else None,
                speciality=r.speciality or doctor.speciality,
            )
        )
    return resolved, rejected
