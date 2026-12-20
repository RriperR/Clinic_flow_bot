from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, select, text

from app.application.registration.phone import normalize_phone
from app.application.reports.actual import period_starts
from app.config import BotSettings
from app.domain.workers.roles import ASSISTANT_POSITIONS, MAIN_BRANCH, Position
from app.infrastructure.db.models import AdminUser, ScheduleIssue, Shift, Worker, WorkerRole
from app.infrastructure.db.positions import Job, roster, save_jobs
from app.infrastructure.db.reports import report_details, reports_for_staff
from app.web_auth import current_employee

router = APIRouter(prefix="/api/staff")
employee_dependency = Depends(current_employee)


class Assignment(BaseModel):
    roles: set[Position]


async def positions(db, worker_id):
    return sorted(
        await db.scalars(
            select(WorkerRole.role).where(WorkerRole.worker_id == worker_id, WorkerRole.branch_id == MAIN_BRANCH)
        )
    )


async def access(db, worker):
    admin = worker.chat_id in BotSettings().admin_chat_ids or bool(
        await db.scalar(select(AdminUser.id).where(AdminUser.chat_id == worker.chat_id))
    )
    roles = await positions(db, worker.id)
    return {
        "roles": roles,
        "can_take_shifts": any(role in roles for role in ASSISTANT_POSITIONS),
        "can_manage_roles": admin,
        "can_view_team": admin or Position.HEAD_NURSE in roles,
    }


@router.get("")
async def list_staff(employee=employee_dependency):
    db, actor = employee
    permissions = await access(db, actor)
    if not permissions["can_view_team"]:
        raise HTTPException(403)
    workers = await db.scalars(select(Worker).where(Worker.is_active.is_(True)).order_by(Worker.full_name))
    reports = await reports_for_staff(db)
    by_worker = {}
    for item in await db.scalars(select(WorkerRole).where(WorkerRole.branch_id == MAIN_BRANCH)):
        by_worker.setdefault(item.worker_id, []).append(item.role)
    return [
        {
            "id": worker.id,
            "name": worker.full_name,
            "roles": sorted(by_worker.get(worker.id, [])),
            "report": reports[worker.id],
        }
        for worker in workers
    ]


@router.get("/report")
async def shift_report(
    start: date | None = None, end: date | None = None, worker_id: int | None = None, employee=employee_dependency
):
    db, actor = employee
    if worker_id is not None and worker_id != actor.id:
        if not (await access(db, actor))["can_view_team"]:
            raise HTTPException(403)
        if not await db.scalar(select(Worker.id).where(Worker.id == worker_id, Worker.is_active.is_(True))):
            raise HTTPException(404)
    today = date.today()
    starts = period_starts(today)
    if (start is None) != (end is None) or (start and end and start > end):
        raise HTTPException(422)
    rows = await report_details(
        db, actor.id if worker_id is None else worker_id, start or min(starts.values()), min(end or today, today)
    )
    return {"today": today, "starts": starts, "rows": rows}


@router.post("/{worker_id}/roles")
async def assign_roles(worker_id: int, data: Assignment, employee=employee_dependency):
    db, actor = employee
    if not (await access(db, actor))["can_manage_roles"]:
        raise HTTPException(403)
    target = await db.get(Worker, worker_id, with_for_update=True)
    if not target or not target.is_active:
        raise HTTPException(404)
    saved = await replace_roles(db, worker_id, data.roles)
    await db.commit()
    return sorted(saved)


def schedule_name(value):
    return " ".join((value or "").casefold().split())


async def upcoming(db, worker, roles):
    # Imported schedules currently identify the doctor by full name only.
    name = schedule_name(worker.full_name) if Position.DOCTOR in roles else ""
    if name:
        doctors = await db.execute(
            select(Worker.id, Worker.full_name)
            .join(WorkerRole)
            .where(WorkerRole.branch_id == MAIN_BRANCH, WorkerRole.role == Position.DOCTOR)
        )
        if [key for key, label in doctors if schedule_name(label) == name] != [worker.id]:
            name = ""

    plan_name = schedule_name(worker.full_name) if set(roles).intersection(ASSISTANT_POSITIONS) else ""
    if plan_name:
        roster = await db.execute(select(Worker.id, Worker.full_name))
        if [key for key, label in roster if schedule_name(label) == plan_name] != [worker.id]:
            plan_name = ""

    stmt = (
        select(Shift, Worker.full_name)
        .outerjoin(Worker, Worker.id == Shift.assistant_id)
        .where(Shift.date >= date.today(), Shift.branch_id == MAIN_BRANCH)
        .order_by(Shift.date, Shift.type.desc(), Shift.id)
    )
    if not set(roles).intersection((*ASSISTANT_POSITIONS, Position.DOCTOR)):
        stmt = stmt.where(Shift.assistant_id == worker.id).limit(10)
    result = []
    for shift, assistant in await db.execute(stmt):
        as_doctor = bool(name and schedule_name(shift.doctor_name) == name)
        planned = bool(plan_name and schedule_name(shift.scheduled_assistant_name) == plan_name)
        if shift.plan:
            as_doctor = Position.DOCTOR in roles and shift.plan.doctor.worker_id == worker.id
            planned = bool(
                shift.plan.assistant
                and shift.plan.assistant.worker_id == worker.id
                and set(roles).intersection(ASSISTANT_POSITIONS)
            )
        if not as_doctor and not planned and shift.assistant_id != worker.id:
            continue
        item = dict(
            id=shift.id,
            doctor=shift.doctor_name,
            speciality=shift.speciality,
            room=shift.cabinet,
            day=shift.date,
            type=shift.type,
        )
        if as_doctor:
            item["team"] = {
                "planned": shift.scheduled_assistant_name,
                "actual": (assistant or shift.assistant_name or "Имя не указано")
                if shift.assistant_id is not None
                else None,
            }
        elif shift.assistant_id == worker.id:
            item["status"] = "signed"
        else:
            item["status"] = "planned" if shift.assistant_id is None else "covered"
        result.append(item)
        if len(result) == 10:
            break
    return result


async def me(employee=employee_dependency):
    db, worker = employee
    permissions = await access(db, worker)
    shifts = await upcoming(db, worker, permissions["roles"])
    report = (await reports_for_staff(db))[worker.id]
    return {
        **permissions,
        "report": report,
        "name": worker.full_name,
        "role": worker.speciality,
        "week": report["shifts_week"],
        "month": report["shifts_month"],
        "shifts": shifts,
    }


class StaffData(BaseModel):
    jobs: list[Job] | None = None
    name: str
    phone: str
    speciality: str = ""
    roles: set[Position]


async def editable(db, actor, target, roles):
    rights = await access(db, actor)
    if not rights["can_view_team"]:
        raise HTTPException(403)
    if target and target.id == actor.id:
        raise HTTPException(403, "Нельзя менять собственную запись")
    if target and (await access(db, target))["can_manage_roles"]:
        raise HTTPException(403, "Сначала снимите права администратора")
    if not rights["can_manage_roles"] and (
        Position.HEAD_NURSE in roles or (target and Position.HEAD_NURSE in await positions(db, target.id))
    ):
        raise HTTPException(403, "Только администратор может менять старших медсестёр")


@router.get("/directory")
async def directory(employee=employee_dependency):
    db, actor = employee
    if not (await access(db, actor))["can_view_team"]:
        raise HTTPException(403)
    jobs = {}
    for a, alias, _ in await roster(db):
        jobs.setdefault(a.worker_id, []).append(
            dict(id=a.id, role=a.role, speciality=a.speciality, alias=alias.label if alias else "")
        )
    workers = await db.scalars(select(Worker).order_by(Worker.full_name))
    by_worker = {}
    for item in await db.scalars(select(WorkerRole).where(WorkerRole.branch_id == MAIN_BRANCH)):
        by_worker.setdefault(item.worker_id, []).append(item.role)
    return [
        {
            "id": w.id,
            "jobs": jobs.get(w.id, []),
            "name": w.full_name,
            "speciality": w.speciality,
            "phone": w.phone,
            "active": w.is_active,
            "roles": by_worker.get(w.id, []),
            "self": actor.id == w.id,
        }
        for w in workers
    ]


@router.post("/directory")
@router.post("/directory/{worker_id}")
async def save_worker(data: StaffData, employee=employee_dependency, worker_id: int | None = None):
    db, actor = employee
    await editable(db, actor, None, data.roles)
    phone = normalize_phone(data.phone)
    if not phone or not data.name.strip() or len(data.speciality) > 255:
        raise HTTPException(422, "Проверьте имя, специальность и номер телефона")
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(:phone)"), {"phone": int(phone)})
    target = await db.get(Worker, worker_id, with_for_update=True) if worker_id is not None else None
    if worker_id is not None and not target:
        raise HTTPException(404)
    await editable(db, actor, target, data.roles)
    for other_id, other_phone in await db.execute(select(Worker.id, Worker.phone)):
        if other_id != worker_id and normalize_phone(other_phone) == phone:
            raise HTTPException(409, "Номер уже есть в справочнике")
    if not target:
        target = Worker(is_active=True)
        db.add(target)
    elif not target.is_active:
        raise HTTPException(409, "Сначала восстановите сотрудника")
    if normalize_phone(target.phone) != phone:
        target.chat_id = None
    target.full_name = data.name.strip()
    target.speciality = data.speciality.strip() or None
    target.phone = phone
    await db.flush()
    await replace_roles(db, target.id, data.roles, data.jobs)
    await db.commit()
    return {"ok": True}


@router.post("/directory/{worker_id}/toggle")
async def change_status(worker_id: int, active: bool, employee=employee_dependency):
    db, actor = employee
    await editable(db, actor, None, set())
    target = await db.get(Worker, worker_id, with_for_update=True)
    if not target:
        raise HTTPException(404)
    await editable(db, actor, target, set())
    target.is_active = active
    if not active:
        target.chat_id = None
    await db.commit()
    return {"ok": True}


async def replace_roles(db, worker_id, roles, jobs=None):
    if Position.HEAD_NURSE in roles:
        roles = roles - {Position.ASSISTANT}
    await save_jobs(db, worker_id, roles, jobs)
    await db.execute(delete(WorkerRole).where(WorkerRole.worker_id == worker_id, WorkerRole.branch_id == MAIN_BRANCH))
    db.add_all(WorkerRole(worker_id=worker_id, branch_id=MAIN_BRANCH, role=role) for role in roles)
    return roles


@router.get("/schedule-issues")
async def schedule_issues(employee=employee_dependency):
    db, actor = employee
    if not (await access(db, actor))["can_manage_roles"]:
        raise HTTPException(403)
    rows = await db.scalars(select(ScheduleIssue).where(ScheduleIssue.day >= date.today()).order_by(ScheduleIssue.day))
    return [f"{r.day:%d.%m.%Y} · {r.message}" for r in rows]
