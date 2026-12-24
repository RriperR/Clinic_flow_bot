from fastapi import Depends

from app.application.directory import require_admin, require_manager
from app.infrastructure.db.staff_store import SqlStaffStore
from app.web_auth import current_employee

employee_dependency = Depends(current_employee)


async def manager(employee=employee_dependency):
    db, actor = employee
    await require_manager(SqlStaffStore(db), actor)
    return employee


async def administrator(employee=employee_dependency):
    db, actor = employee
    await require_admin(SqlStaffStore(db), actor)
    return employee


manager_dependency = Depends(manager)
admin_dependency = Depends(administrator)
