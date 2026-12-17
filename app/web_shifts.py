from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from app.application.shifts.admin_use_case import ShiftAdminService
from app.application.shifts.use_case import ShiftService
from app.domain.workers.roles import MAIN_BRANCH, Position
from app.infrastructure.db.mappers import to_worker_entity
from app.infrastructure.db.models import Shift, Worker, WorkerRole
from app.infrastructure.db.repositories import SqlAlchemyShiftRepository, SqlAlchemyWorkerRepository
from app.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork
from app.staff import access, employee_dependency

router = APIRouter(prefix="/api/shifts")
workers = SqlAlchemyWorkerRepository()
shifts = SqlAlchemyShiftRepository()
service = ShiftService(workers, shifts, SqlAlchemyUnitOfWork)
admin = ShiftAdminService(workers, shifts)


class Selection(BaseModel):
    day: date
    slot: str
    action: Literal["take", "cancel", "manual", "create", "delete"]
    target: int


async def doctors(db):
    result = await db.scalars(
        select(Worker)
        .join(WorkerRole)
        .where(WorkerRole.role == Position.DOCTOR, WorkerRole.branch_id == MAIN_BRANCH, Worker.is_active.is_(True))
        .order_by(Worker.full_name)
    )
    return [{"id": w.id, "name": w.full_name} for w in result]


@router.get("")
async def options(employee=employee_dependency):
    db, worker = employee
    permissions = await access(db, worker)
    assistant = Position.ASSISTANT in permissions["roles"]
    manager = permissions["can_manage_roles"]
    if not assistant and not manager:
        raise HTTPException(403)
    slot, day = service.guess_shift_type_from_now()
    result = {"day": day, "slot": slot, "assistant": assistant, "manager": manager}
    if not slot:
        return result
    current = None
    free = []
    if assistant:
        offer = await service.prepare_signup(to_worker_entity(worker), day, slot)
        current = offer.current_shift
        free = offer.free_shifts
    return {
        **result,
        "current": {"id": current.id, "name": current.doctor_name} if current else None,
        "free": free,
        "doctors": await doctors(db),
        "slots": [
            {"id": row.id, "name": row.doctor_name, "occupied": row.assistant_id is not None}
            for row in await admin.list_today_shifts()
            if row.type == slot
        ]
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
    elif Position.ASSISTANT not in permissions["roles"]:
        raise HTTPException(403)
    doctor = None
    if data.action in {"create", "manual"}:
        doctor = next((d for d in await doctors(db) if d["id"] == data.target), None)
        if not doctor or (data.action == "manual" and data.target == worker.id):
            raise HTTPException(422)
    slot, day = service.guess_shift_type_from_now()
    if not slot or (day, slot) != (data.day, data.slot):
        raise HTTPException(409)
    if data.action == "take":
        ok = (await service.signup_by_shift_id(to_worker_entity(worker), day, slot, data.target)).success
    elif data.action == "manual":
        ok = (await service.confirm_manual_signup(to_worker_entity(worker), data.target, day, slot)).success
    elif data.action == "create":
        ok = await admin.create_shift_today(doctor["name"], slot)
    elif data.action == "delete":
        ok = await admin.delete_shift_today(data.target)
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
