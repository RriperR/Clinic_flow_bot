from collections import defaultdict
from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.application.shifts.use_case import ShiftService
from app.domain.workers.roles import MAIN_BRANCH, Position
from app.infrastructure.db.audit import record
from app.infrastructure.db.mappers import to_worker_entity
from app.infrastructure.db.models import Shift, ShiftPlan
from app.infrastructure.db.positions import roster
from app.infrastructure.db.repositories import SqlAlchemyShiftRepository, SqlAlchemyWorkerRepository
from app.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork
from app.text_utils import name_key as key
from app.web_access import access, employee_dependency

router = APIRouter(prefix="/api/shifts")
workers = SqlAlchemyWorkerRepository()
shifts = SqlAlchemyShiftRepository()
service = ShiftService(workers, shifts, SqlAlchemyUnitOfWork)


class Selection(BaseModel):
    day: date
    slot: str
    action: Literal["take", "cancel", "manual", "create", "delete"]
    target: int
    position_id: int | None = None
    extra_confirmed: bool = False


async def doctors(db):
    return {
        a.id: (a, w, alias.label if alias else None)
        for a, alias, w in await roster(db)
        if a.role == Position.DOCTOR and w.is_active
    }


def choice_labels(choices):
    """Use one distinguishing detail only when names in the same list collide."""
    groups = defaultdict(list)
    labels = {}
    for item_id, name, *details in choices:
        labels[item_id] = " ".join((name or "").split()) or "Врач не указан"
        groups[key(labels[item_id])].append((item_id, details))
    for group in groups.values():
        if len(group) < 2:
            continue
        for index in range(len(group[0][1])):
            values = {key(details[index]) for _, details in group}
            if "" not in values and len(values) == len(group):
                for item_id, details in group:
                    labels[item_id] += f" · {details[index]}"
                break
        else:
            for item_id, _ in group:
                labels[item_id] += f" · №{item_id}"
    return labels


async def slots(db, day, slot, lock=False):
    stmt = select(Shift).where(Shift.branch_id == MAIN_BRANCH, Shift.date == day, Shift.type == slot).order_by(Shift.id)
    return list(await db.scalars(stmt.with_for_update() if lock else stmt))


async def choose(db, worker, data, day, slot):
    if data.position_id != data.target:
        raise HTTPException(422)
    people = await doctors(db)
    if data.target not in people:
        raise HTTPException(409)
    position, doctor, _ = people[data.target]
    manual = data.action == "manual"
    if manual and doctor.id == worker.id:
        raise HTTPException(422)
    rows = await slots(db, day, slot, lock=True)
    if manual and any(r.assistant_id == worker.id for r in rows):
        raise HTTPException(409)
    matches = [r for r in rows if r.plan and r.plan.doctor_position == position.id]
    legacy = [r for r in rows if not r.plan and key(r.doctor_name) == key(doctor.full_name)]
    if legacy:
        if sum(key(w.full_name) == key(doctor.full_name) for _, w, _ in people.values()) > 1:
            raise HTTPException(409, "Выберите конкретную смену из графика")
        matches.extend(legacy)
    if matches and not manual:
        raise HTTPException(409)
    free = [r for r in matches if r.assistant_id is None]
    if manual and matches and not free and not data.extra_confirmed:
        raise HTTPException(412, "У врача уже есть ассистент")
    if free:
        row = min(free, key=lambda r: not (r.plan and r.plan.assistant and r.plan.assistant.worker_id == worker.id))
    else:
        row = Shift(
            date=day,
            type=slot,
            doctor_name=doctor.full_name,
            speciality=position.speciality,
            manual=manual,
            plan=ShiftPlan(doctor_position=position.id),
        )
        db.add(row)
    if manual:
        row.assistant_id = worker.id
        row.assistant_name = worker.full_name
    try:
        if not manual:
            await db.flush()
            record(db, worker.id, "shift.create", row.id, day=str(day), slot=slot, position=position.id)
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409) from exc
    return True


@router.get("")
async def options(employee=employee_dependency):
    db, worker = employee
    permissions = await access(db, worker)
    assistant = permissions["can_take_shifts"]
    manager = permissions["can_manage_roles"]
    if not assistant and not manager:
        raise HTTPException(403)
    slot, day = service.guess_shift_type_from_now()
    result = {"day": day, "slot": slot, "assistant": assistant, "manager": manager}
    if not slot:
        return result
    people = await doctors(db)
    rows = await slots(db, day, slot)
    current = next((r for r in rows if r.assistant_id == worker.id), None)

    def slot_labels(items):
        return choice_labels(
            (
                r.id,
                r.doctor_name,
                f"каб. {r.cabinet}" if r.cabinet else None,
                r.speciality,
                people[r.plan.doctor_position][2] if r.plan and r.plan.doctor_position in people else None,
            )
            for r in items
        )

    manual = choice_labels(
        (a.id, w.full_name, a.speciality, alias) for a, w, alias in people.values() if manager or w.id != worker.id
    )
    management = slot_labels(rows) if manager else {}
    free = []
    if assistant and not current:
        available = [r for r in rows if r.assistant_id is None and (not r.plan or r.plan.doctor_id != worker.id)]
        labels = slot_labels(available)
        for row in available:
            preferred = (
                row.plan.assistant and row.plan.assistant.worker_id == worker.id
                if row.plan
                else row.scheduled_assistant_name and key(row.scheduled_assistant_name) == key(worker.full_name)
            )
            free.append(dict(shift_id=row.id, label=("⭐ " if preferred else "") + labels[row.id]))
    return {
        **result,
        "current": dict(id=current.id, name=current.doctor_name) if current else None,
        "free": sorted(free, key=lambda f: not f["label"].startswith("⭐")),
        "doctors": [dict(id=i, name=name) for i, name in manual.items()],
        "slots": [dict(id=r.id, name=management[r.id], occupied=r.assistant_id is not None) for r in rows]
        if manager
        else [],
    }


@router.post("")
async def change(data: Selection, employee=employee_dependency):
    db, worker = employee
    permissions = await access(db, worker)
    if data.action in {"create", "delete"}:
        if not permissions["can_manage_roles"]:
            raise HTTPException(403)
    elif not permissions["can_take_shifts"]:
        raise HTTPException(403)
    slot, day = service.guess_shift_type_from_now()
    if not slot or (day, slot) != (data.day, data.slot):
        raise HTTPException(409)
    if data.action == "take":
        row = await db.get(Shift, data.target)
        if not row or row.branch_id != MAIN_BRANCH or (row.plan and row.plan.doctor_id == worker.id):
            raise HTTPException(409)
        actor = to_worker_entity(worker)
        # Signup owns a separate transaction. Release the read connection before waiting for it.
        await db.rollback()
        ok = (await service.signup_by_shift_id(actor, day, slot, data.target)).success
    elif data.action in {"manual", "create"}:
        ok = await choose(db, worker, data, day, slot)
    elif data.action == "delete":
        row = await db.scalar(
            select(Shift)
            .where(Shift.id == data.target, Shift.date == day, Shift.type == slot, Shift.branch_id == MAIN_BRANCH)
            .with_for_update()
        )
        if not row:
            raise HTTPException(409)
        record(db, worker.id, "shift.delete", row.id, day=str(day), slot=slot, assistant=row.assistant_id)
        await db.delete(row)
        await db.commit()
        ok = True
    else:
        row = await db.scalar(
            select(Shift)
            .where(Shift.id == data.target, Shift.type == slot, Shift.date == day, Shift.assistant_id == worker.id)
            .with_for_update()
        )
        ok = row is not None
        if row:
            if row.manual:
                await db.delete(row)
            else:
                row.assistant_id = row.assistant_name = None
            await db.commit()
    if not ok:
        raise HTTPException(409)
    return {"ok": True}
