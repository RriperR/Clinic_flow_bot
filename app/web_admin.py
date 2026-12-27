from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.application import management as use_cases
from app.infrastructure.db.admin_store import SqlAdminStore
from app.web_access import admin_dependency

router = APIRouter(prefix="/api/admin")


class RoomConfig(BaseModel):
    branch_id: int | None = None
    id: int | None = None
    name: str = Field(max_length=100)
    aliases: list[str] = Field(default_factory=list, max_length=50)


class Edit(BaseModel):
    branch_id: int | None = None
    kind: Literal["room", "item"]
    action: Literal["create", "rename", "archive", "restore", "delete"]
    id: int | None = None
    room: int | None = None
    name: str = Field(default="", max_length=150)


@router.get("")
async def overview(employee=admin_dependency):
    db, actor = employee
    return await use_cases.overview(
        SqlAdminStore(db),
        actor,
    )


@router.post("/rights/{worker_id}")
async def rights(worker_id: int, grant: bool, employee=admin_dependency):
    db, actor = employee
    return await use_cases.rights(SqlAdminStore(db), actor, worker_id, grant)


@router.post("/sterilization")
async def configure_room(data: RoomConfig, employee=admin_dependency):
    db, actor = employee
    return await use_cases.configure_room(SqlAdminStore(db), actor, data)


@router.post("/catalog")
async def catalog(data: Edit, employee=admin_dependency):
    db, actor = employee
    return await use_cases.catalog(SqlAdminStore(db), actor, data)


@router.get("/audit")
async def audit(before: int | None = None, employee=admin_dependency):
    db, actor = employee
    return await use_cases.audit(SqlAdminStore(db), actor, before)


@router.get("/status")
async def status(employee=admin_dependency):
    from app.diagnostics import diagnostics

    db, _ = employee
    return await diagnostics(db)
