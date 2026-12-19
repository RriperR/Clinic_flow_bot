from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, text

from app.domain.workers.roles import MAIN_BRANCH, Position
from app.infrastructure.db.models import Appointment, SheetAlias, Worker


def key(value):
    return " ".join((value or "").casefold().split())


class Job(BaseModel):
    id: int | None = None
    role: Position
    speciality: str = Field(default="", max_length=255)
    alias: str = Field(default="", max_length=80)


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
        raise HTTPException(422, "Проверьте должности")
    aliases = {a.key: a for a in await db.scalars(select(SheetAlias))}
    seen = set()
    for j in jobs:
        label = " ".join(j.alias.split())
        spec = j.speciality.strip()
        if (j.role, key(spec)) in seen or key(label) in {"n", "-----------"} or label.startswith("#"):
            raise HTTPException(422, "Повтор специальности или служебное имя")
        seen.add((j.role, key(spec)))
        if j.id is None:
            a = Appointment(worker_id=worker_id, branch_id=MAIN_BRANCH, role=j.role, speciality=spec)
            db.add(a)
            await db.flush()
        else:
            a = current.pop(j.id, None)
            if not a or a.role != j.role:
                raise HTTPException(409)
            a.speciality = spec
        existing = await db.get(SheetAlias, a.id)
        if not label:
            if existing:
                await db.delete(existing)
            continue
        taken = aliases.get(key(label))
        if taken and taken.appointment_id != a.id:
            raise HTTPException(409, "Имя в расписании занято")
        alias = existing or SheetAlias(appointment_id=a.id)
        alias.label, alias.key = label, key(label)
        aliases[alias.key] = alias
        db.add(alias)
    for a in current.values():
        a.active = False
