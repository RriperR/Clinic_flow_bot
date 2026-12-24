"""Shared PWA access checks. Team access includes head nurses, administration does not."""

from fastapi import Depends, HTTPException
from sqlalchemy import select

from app.config import BotSettings
from app.domain.workers.roles import can_take_shifts, Position
from app.infrastructure.db.models import AdminUser
from app.infrastructure.db.positions import positions as positions
from app.web_auth import current_employee

employee_dependency = Depends(current_employee)


def admin_filter(worker):
    by_id = AdminUser.worker_id == worker.id
    if not worker.chat_id:
        return by_id
    return by_id | (AdminUser.worker_id.is_(None) & (AdminUser.chat_id == worker.chat_id))


async def is_admin(db, worker):
    return worker.chat_id in BotSettings().admin_chat_ids or bool(
        await db.scalar(select(AdminUser.id).where(admin_filter(worker)))
    )


async def access(db, worker):
    admin = await is_admin(db, worker)
    roles = await positions(db, worker.id)
    return {
        "roles": roles,
        "can_take_shifts": can_take_shifts(roles),
        "can_manage_roles": admin,
        "can_view_team": admin or Position.HEAD_NURSE in roles,
    }


async def require_manager(db, actor):
    rights = await access(db, actor)
    if not rights["can_view_team"]:
        raise HTTPException(403)
    return rights


async def manager(employee=employee_dependency):
    await require_manager(*employee)
    return employee


async def administrator(employee=employee_dependency):
    if not await is_admin(*employee):
        raise HTTPException(403)
    return employee


manager_dependency = Depends(manager)
admin_dependency = Depends(administrator)
