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
from app.infrastructure.db.models import Branch, Cabinet, Shift, ShiftPlan
from app.infrastructure.db.positions import roster
from app.infrastructure.db.repositories import SqlAlchemyShiftRepository, SqlAlchemyWorkerRepository
from app.infrastructure.db.sterilization import rooms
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
    target: int | Literal["sterilization"]
    position_id: int | None = None
    cabinet_id: int | None = None
    branch_id: int | None = None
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
    stmt = select(Shift).where(Shift.date == day, Shift.type == slot).order_by(Shift.id)
    return list(await db.scalars(stmt.with_for_update() if lock else stmt))


async def locked_room(db, cabinet_id):
    available = await rooms(db, lock=True)
    if cabinet_id is None and len(available) == 1:
        cabinet_id = next(iter(available))
    if cabinet_id not in available:
        raise HTTPException(409, "Выберите действующую стерилизационную")
    return cabinet_id, available[cabinet_id]


def check_occupancy(matches, data):
    if not data.extra_confirmed and any(row.assistant_id is not None for row in matches):
        raise HTTPException(412, "В эту стерилизационную уже записались")


async def choose(db, worker, data, day, slot):
    manual = data.action == "manual"
    sterile = data.target == "sterilization"
    if data.position_id != (None if sterile else data.target):
        raise HTTPException(422)
    if not sterile and data.cabinet_id is not None:
        raise HTTPException(422)
    # Lock the cabinet before reading occupancy, including when no shift exists yet.
    if sterile:
        cabinet_id, name = await locked_room(db, data.cabinet_id)
        branch = (await db.get(Cabinet, cabinet_id)).branch_id
    else:
        choices = list(await db.scalars(select(Branch.id)))
        branch = data.branch_id
        if branch is None and len(choices) <= 1:
            branch = choices[0] if choices else MAIN_BRANCH
        if branch is None or (choices and branch not in choices):
            raise HTTPException(409, "Выберите филиал")
    rows = await slots(db, day, slot, lock=True)
    if manual and any(r.assistant_id == worker.id for r in rows):
        raise HTTPException(409)
    rows = [r for r in rows if r.branch_id == branch]
    if sterile:
        speciality = "Стерилизация"
        matches = [r for r in rows if r.cabinet_id == cabinet_id]
        if manual:
            check_occupancy(matches, data)
    else:
        people = await doctors(db)
        if data.target not in people:
            raise HTTPException(409)
        position, doctor, _ = people[data.target]
        if manual and doctor.id == worker.id:
            raise HTTPException(422)
        name, speciality = doctor.full_name, position.speciality
        matches = [r for r in rows if r.plan and r.plan.doctor_position == position.id]
        matches.extend(r for r in rows if not r.plan and r.doctor_id == doctor.id)
    if manual and not sterile and len({r.cabinet_id for r in matches}) > 1:
        raise HTTPException(409, "Выберите нужный кабинет в расписании")
    if manual and not data.extra_confirmed and any(r.chair_no and r.assistant_id is not None for r in matches):
        raise HTTPException(412, "У этого врача уже есть ассистент")
    if matches and not manual and not sterile:
        raise HTTPException(409)
    free = [r for r in matches if r.assistant_id is None]
    if manual and matches and not free and not data.extra_confirmed:
        raise HTTPException(412, "На смену уже записались")
    if free and (manual or not sterile):
        row = min(free, key=lambda r: r.planned_id != worker.id)
    else:
        # A confirmed extra assistant joins the same doctor's session.
        shared = matches[0] if manual and matches and not sterile else None
        row = Shift(
            session_id=shared.session_id if shared else None,
            legacy_doctor_id=shared.doctor_id if shared else None,
            branch_id=branch,
            date=day,
            type=slot,
            doctor_name=name,
            cabinet_id=cabinet_id if sterile else (shared.cabinet_id if shared else None),
            cabinet=name if sterile else (shared.cabinet if shared and not shared.chair_no else None),
            speciality=speciality,
            manual=manual,
            plan=None if sterile else ShiftPlan(doctor_position=data.position_id),
        )
        db.add(row)
    if manual:
        row.assistant_id = worker.id
        row.assistant_name = worker.full_name
    try:
        if manual:
            await db.flush()
            record(db, worker.id, "shift.signup", row.id, manual=bool(row.manual))
        else:
            await db.flush()
            record(
                db,
                worker.id,
                "shift.create",
                row.id,
                day=str(day),
                slot=slot,
                position=data.position_id,
                cabinet=row.cabinet_id,
            )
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
    cabinets = await rooms(db)
    rows = await slots(db, day, slot)
    branches = dict((await db.execute(select(Branch.id, Branch.name).order_by(Branch.id))).all())
    if len(branches) > 1 and MAIN_BRANCH in branches:
        for room_id, name in cabinets.items():
            if name == "Стерилизационная" and (await db.get(Cabinet, room_id)).branch_id == MAIN_BRANCH:
                cabinets[room_id] = f"{name} ({branches[MAIN_BRANCH]})"
    current = next((r for r in rows if r.assistant_id == worker.id), None)

    avatars = {w.id: w.avatar_key for _, w, _ in people.values() if w.avatar_key}
    names = {w.id: w.full_name for _, w, _ in people.values()}

    def slot_labels(items):
        return choice_labels(
            (
                r.id,
                cabinets.get(r.cabinet_id)
                or (
                    (names.get(r.doctor_id) or r.doctor_name or "Врач")
                    + (f" · каб. {r.room_label}" if r.chair_no else "")
                    + (" · " + branches[r.branch_id] if r.branch_id in branches and len(branches) > 1 else "")
                ),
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
        available = [
            r
            for r in rows
            if r.assistant_id is None
            and r.doctor_id != worker.id
            and (r.cabinet_id in cabinets or key(r.doctor_name) != "стерилизационная")
        ]
        labels = slot_labels(available)
        for row in available:
            preferred = row.planned_id == worker.id
            free.append(
                dict(
                    shift_id=row.id,
                    avatar=avatars.get(row.doctor_id),
                    cabinet_id=row.cabinet_id,
                    label=("⭐ " if preferred else "") + labels[row.id],
                )
            )
    return {
        **result,
        "branches": [dict(id=i, name=n) for i, n in branches.items()],
        "current": dict(id=current.id, avatar=avatars.get(current.doctor_id), name=slot_labels([current])[current.id])
        if current
        else None,
        "free": sorted(free, key=lambda f: not f["label"].startswith("⭐")),
        "rooms": [dict(id=i, name=name) for i, name in cabinets.items()],
        "doctors": [dict(id=i, name=name, avatar=people[i][1].avatar_key) for i, name in manual.items()],
        "slots": [dict(id=r.id, name=management[r.id], occupied=r.assistant_id is not None) for r in rows]
        if manager
        else [],
    }


@router.post("")
async def change(data: Selection, employee=employee_dependency):
    db, worker = employee
    permissions = await access(db, worker)
    if data.target == "sterilization" and data.action not in {"manual", "create"}:
        raise HTTPException(422)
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
        if not row or row.doctor_id == worker.id:
            raise HTTPException(409)
        if row.cabinet_id is not None and (row.chair_no or row.cabinet_id in await rooms(db)):
            cabinet_id = row.cabinet_id
            if row.chair_no:
                room = await db.get(Cabinet, cabinet_id, with_for_update=True)
                if not room or not room.is_active:
                    raise HTTPException(409)
            else:
                await locked_room(db, cabinet_id)
            # Re-read after the lock. A concurrent signup may just have committed.
            db.expire(row)
            candidates = await slots(db, day, slot, lock=True)
            matches = [r for r in candidates if r.cabinet_id == cabinet_id]
            selected = next((r for r in matches if r.id == data.target), None)
            if (
                not selected
                or selected.doctor_id == worker.id
                or selected.assistant_id is not None
                or any(r.assistant_id == worker.id for r in candidates)
            ):
                raise HTTPException(409)
            if selected.chair_no:
                if not data.extra_confirmed and any(
                    r.doctor_id == selected.doctor_id and r.doctor_id is not None and r.assistant_id is not None
                    for r in matches
                ):
                    raise HTTPException(412, "У этого врача уже есть ассистент")
            else:
                check_occupancy(matches, data)
            record(db, worker.id, "shift.signup", selected.id, manual=False)
            selected.assistant_id, selected.assistant_name = worker.id, worker.full_name
            try:
                await db.commit()
            except IntegrityError as exc:
                await db.rollback()
                raise HTTPException(409) from exc
            return {"ok": True}
        if key(row.doctor_name) == "стерилизационная":
            raise HTTPException(409)
        actor = to_worker_entity(worker)
        # Signup owns a separate transaction. Release the read connection before waiting for it.
        await db.rollback()
        ok = (await service.signup_by_shift_id(actor, day, slot, data.target)).success
    elif data.action in {"manual", "create"}:
        ok = await choose(db, worker, data, day, slot)
    elif data.action == "delete":
        row = await db.scalar(
            select(Shift).where(Shift.id == data.target, Shift.date == day, Shift.type == slot).with_for_update()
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
            record(db, worker.id, "shift.cancel", row.id)
            if row.manual:
                await db.delete(row)
            else:
                row.assistant_id = row.assistant_name = None
            await db.commit()
    if not ok:
        raise HTTPException(409)
    return {"ok": True}
