from datetime import date

from fastapi import APIRouter
from pydantic import BaseModel

from app.application import directory as use_cases
from app.domain.workers.roles import Position
from app.infrastructure.db.staff_store import SqlStaffStore
from app.presentation.jobs import Job
from app.web_access import (
    admin_dependency,
    employee_dependency,
    manager_dependency,
)

router = APIRouter(prefix="/api/staff")


class Assignment(BaseModel):
    roles: set[Position]
    expected: set[Position] | None = None


class StaffData(BaseModel):
    version: int | None = None
    jobs: list[Job] | None = None
    name: str
    phone: str | None
    speciality: str = ""
    roles: set[Position]


@router.get("")
async def list_staff(employee=manager_dependency):
    db, actor = employee
    return await use_cases.list_staff(
        SqlStaffStore(db),
        actor,
    )


@router.get("/today")
async def today(employee=manager_dependency):
    db, _ = employee
    return await use_cases.coverage(SqlStaffStore(db), date.today())


@router.get("/report")
async def shift_report(
    start: date | None = None,
    end: date | None = None,
    worker_id: int | None = None,
    doctor: bool = False,
    employee=employee_dependency,
):
    db, actor = employee
    return await use_cases.shift_report(SqlStaffStore(db), actor, start, end, worker_id, doctor)


@router.post("/{worker_id}/roles")
async def assign_roles(worker_id: int, data: Assignment, employee=admin_dependency):
    db, actor = employee
    return await use_cases.assign_roles(SqlStaffStore(db), actor, worker_id, data)


async def me(employee=employee_dependency):
    db, actor = employee
    return await use_cases.me(
        SqlStaffStore(db),
        actor,
    )


@router.get("/directory")
async def directory(include_archived: bool = False, employee=manager_dependency):
    db, actor = employee
    return await use_cases.directory(SqlStaffStore(db), actor, include_archived)


@router.post("/directory")
@router.post("/directory/{worker_id}")
async def save_worker(data: StaffData, employee=employee_dependency, worker_id: int | None = None):
    db, actor = employee
    return await use_cases.save_worker(SqlStaffStore(db), actor, data, worker_id)


@router.post("/directory/{worker_id}/reset-access")
async def reset_access(worker_id: int, employee=manager_dependency):
    db, actor = employee
    return await use_cases.reset_access(SqlStaffStore(db), actor, worker_id)


@router.post("/directory/{worker_id}/toggle")
async def change_status(worker_id: int, active: bool, version: int | None = None, employee=employee_dependency):
    db, actor = employee
    return await use_cases.change_status(SqlStaffStore(db), actor, worker_id, active, version)


@router.get("/schedule-issues")
async def schedule_issues(employee=admin_dependency):
    db, actor = employee
    return await use_cases.schedule_issues(
        SqlStaffStore(db),
        actor,
    )
