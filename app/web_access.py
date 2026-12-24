from fastapi import Depends, HTTPException

from app.infrastructure.db.access import access, is_admin
from app.infrastructure.db.positions import positions as positions
from app.web_auth import current_employee

employee_dependency = Depends(current_employee)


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
