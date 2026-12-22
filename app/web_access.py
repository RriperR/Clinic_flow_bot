"""Shared PWA access checks. Team access includes head nurses, administration does not."""

from fastapi import Depends, HTTPException
from sqlalchemy import select

from app.config import BotSettings
from app.domain.workers.roles import ASSISTANT_POSITIONS, MAIN_BRANCH, Position
from app.infrastructure.db.models import AdminUser, Appointment
from app.web_auth import current_employee

employee_dependency = Depends(current_employee)


async def positions(db, worker_id):
    return sorted(
        await db.scalars(
            select(Appointment.role)
            .distinct()
            .where(Appointment.active, Appointment.worker_id == worker_id, Appointment.branch_id == MAIN_BRANCH)
        )
    )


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
        "can_take_shifts": any(role in roles for role in ASSISTANT_POSITIONS),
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
