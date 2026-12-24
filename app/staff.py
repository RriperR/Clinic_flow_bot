from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, select, text

from app.application.registration.phone import normalize_phone
from app.application.reports.actual import period_starts
from app.domain.workers.roles import ASSISTANT_POSITIONS, MAIN_BRANCH, Position
from app.infrastructure.db.audit import record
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
from app.infrastructure.db.positions import InvalidJobError, Job, JobConflictError, roster, save_jobs
from app.infrastructure.db.reports import report_details, reports_for_staff
from app.infrastructure.db.sterilization import rooms
from app.web_access import (
    access,
    admin_dependency,
    employee_dependency,
    is_admin,
    manager_dependency,
    positions,
    require_manager,
)

router = APIRouter(prefix="/api/staff")


class Assignment(BaseModel):
    roles: set[Position]


@router.get("")
async def list_staff(employee=manager_dependency):
    db, _ = employee
    workers = await db.scalars(select(Worker).where(Worker.active_employee).order_by(Worker.full_name))
    reports = await reports_for_staff(db)
    by_worker = {}
    for item in await db.execute(
        select(Appointment.worker_id, Appointment.role)
        .where(Appointment.branch_id == MAIN_BRANCH, Appointment.active)
        .distinct()
    ):
        by_worker.setdefault(item.worker_id, []).append(item.role)
    return [
        {
            "id": worker.id,
            "name": worker.full_name,
            "avatar": worker.avatar_key,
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
        await require_manager(db, actor)
        if not await db.scalar(select(Worker.id).where(Worker.id == worker_id, Worker.active_employee)):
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
async def assign_roles(worker_id: int, data: Assignment, employee=admin_dependency):
    db, actor = employee
    target = await db.get(Worker, worker_id, with_for_update=True)
    if not target or not target.active_employee:
        raise HTTPException(404)
    previous = await positions(db, worker_id)
    saved = await replace_roles(db, worker_id, data.roles)
    record(db, actor.id, "staff.roles", worker_id, previous=previous, roles=sorted(saved))
    await db.commit()
    return sorted(saved)


async def upcoming(db, worker, roles):
    stmt = select(Shift).where(Shift.date >= date.today()).order_by(Shift.date, Shift.type.desc(), Shift.id)
    if not set(roles).intersection((*ASSISTANT_POSITIONS, Position.DOCTOR)):
        stmt = stmt.where(Shift.assistant_id == worker.id).limit(10)
    result = []
    people = (await db.execute(select(Worker.id, Worker.full_name, Worker.avatar_key, Worker.is_active))).all()
    names = {w.id: w.full_name for w in people}
    avatars = {w.id: w.avatar_key for w in people if w.is_active and w.avatar_key}
    cabinets = await rooms(db, active=False)
    for shift in await db.scalars(stmt):
        assistant = names.get(shift.assistant_id)
        as_doctor = Position.DOCTOR in roles and shift.doctor_id == worker.id
        planned = shift.planned_id == worker.id and set(roles).intersection(ASSISTANT_POSITIONS)
        if not as_doctor and not planned and shift.assistant_id != worker.id:
            continue
        item = dict(
            id=shift.id,
            doctor=cabinets.get(shift.cabinet_id) or names.get(shift.doctor_id) or shift.doctor_name,
            avatar=avatars.get(shift.doctor_id),
            speciality=shift.speciality,
            room=shift.room_label,
            day=shift.date,
            type=shift.type,
        )
        if as_doctor:
            item["team"] = {
                **({"planned_avatar": avatars[shift.planned_id]} if shift.planned_id in avatars else {}),
                **({"actual_avatar": avatars[shift.assistant_id]} if shift.assistant_id in avatars else {}),
                "planned": names.get(shift.planned_id) or shift.scheduled_assistant_name,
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
        "avatar": worker.avatar_key,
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
    phone: str | None
    speciality: str = ""
    roles: set[Position]


async def editable(db, actor, target, roles):
    rights = await require_manager(db, actor)
    if target and target.id == actor.id:
        raise HTTPException(403, "Нельзя менять собственную запись")
    if target and await is_admin(db, target):
        raise HTTPException(403, "Сначала снимите права администратора")
    if not rights["can_manage_roles"] and (
        Position.HEAD_NURSE in roles or (target and Position.HEAD_NURSE in await positions(db, target.id))
    ):
        raise HTTPException(403, "Только администратор может менять старших медсестёр")


@router.get("/directory")
async def directory(employee=manager_dependency):
    db, actor = employee
    jobs = {}
    for a, alias, _ in await roster(db):
        jobs.setdefault(a.worker_id, []).append(
            dict(id=a.id, role=a.role, speciality=a.speciality, alias=alias.label if alias else "")
        )
    workers = await db.scalars(select(Worker).where(Worker.active_employee).order_by(Worker.full_name))
    by_worker = {}
    for item in await db.execute(
        select(Appointment.worker_id, Appointment.role)
        .where(Appointment.branch_id == MAIN_BRANCH, Appointment.active)
        .distinct()
    ):
        by_worker.setdefault(item.worker_id, []).append(item.role)
    return [
        {
            "id": w.id,
            "jobs": jobs.get(w.id, []),
            "name": w.full_name,
            "avatar": w.avatar_key,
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
    if data.name.strip().casefold() in {"стерилизационная", "-----------"}:
        raise HTTPException(422, "Служебное имя")
    if not data.name.strip() or len(data.speciality) > 255:
        raise HTTPException(422, "Проверьте имя, специальность и номер телефона")
    if phone and db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(:phone)"), {"phone": int(phone)})
    target = await db.get(Worker, worker_id, with_for_update=True) if worker_id is not None else None
    if worker_id is not None and not target:
        raise HTTPException(404)
    await editable(db, actor, target, data.roles)
    if phone is None:
        if not target or (target.phone or "").strip() or (data.phone or "").strip():
            raise HTTPException(422, "Укажите корректный номер телефона")
    else:
        for other_id, other_phone in await db.execute(select(Worker.id, Worker.phone)):
            if other_id != worker_id and normalize_phone(other_phone) == phone:
                raise HTTPException(409, "Номер уже есть в справочнике")
    changes = {}
    if target:
        previous = await positions(db, target.id)
        if target.full_name != data.name.strip():
            changes["name"] = [target.full_name, data.name.strip()]
        if normalize_phone(target.phone) != phone:
            changes["phone"] = [normalize_phone(target.phone), phone]
        if (target.speciality or "") != data.speciality.strip():
            changes["speciality"] = [target.speciality, data.speciality.strip()]
    else:
        if not data.roles:
            raise HTTPException(422, "Выберите должность")
        previous = []
        target = Worker(is_active=True)
        db.add(target)
    if not target.active_employee:
        raise HTTPException(409, "Сначала восстановите сотрудника")
    if normalize_phone(target.phone) != phone:
        target.chat_id = None
        target.phone = phone
    target.full_name = data.name.strip()
    target.speciality = data.speciality.strip() or None
    await db.flush()
    roles = await replace_roles(db, target.id, data.roles, data.jobs)
    record(
        db,
        actor.id,
        "staff.create" if worker_id is None else "staff.update",
        target.id,
        previous=previous,
        roles=sorted(roles),
        changes=changes,
    )
    await db.commit()
    return {"ok": True}


@router.post("/directory/{worker_id}/reset-access")
async def reset_access(worker_id: int, employee=manager_dependency):
    db, actor = employee
    target = await db.get(Worker, worker_id, with_for_update=True)
    if not target or not target.active_employee:
        raise HTTPException(404)
    await editable(db, actor, target, set())
    await db.execute(delete(LoginCode).where(LoginCode.worker_id == target.id))
    account = await db.scalar(select(Account).where(Account.worker_id == worker_id))
    if account:
        account.key_offer_seen = False
        linked = select(LoginIdentity.id).where(LoginIdentity.account_id == account.id)
        sessions = select(WebSession.digest).where(WebSession.identity_id.in_(linked))
        await db.execute(delete(PasskeyChallenge).where(PasskeyChallenge.session_digest.in_(sessions)))
        await db.execute(delete(WebSession).where(WebSession.identity_id.in_(linked)))
        await db.execute(
            delete(LoginIdentity).where(LoginIdentity.account_id == account.id, LoginIdentity.provider == "passkey")
        )
    record(db, actor.id, "staff.reset_access", worker_id)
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
    record(db, actor.id, "staff.activate" if active else "staff.deactivate", target.id)
    target.is_active = active
    if not active:
        target.chat_id = None
    await db.commit()
    return {"ok": True}


async def replace_roles(db, worker_id, roles, jobs=None):
    if Position.HEAD_NURSE in roles:
        roles = roles - {Position.ASSISTANT}
    try:
        await save_jobs(db, worker_id, roles, jobs)
    except InvalidJobError as exc:
        raise HTTPException(422, str(exc)) from exc
    except JobConflictError as exc:
        raise HTTPException(409, str(exc) or None) from exc
    return roles


@router.get("/schedule-issues")
async def schedule_issues(employee=admin_dependency):
    db, _ = employee
    rows = await db.scalars(select(ScheduleIssue).where(ScheduleIssue.day >= date.today()).order_by(ScheduleIssue.day))
    return [f"{r.day:%d.%m.%Y} · {r.message}" for r in rows]
