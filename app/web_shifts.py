from contextlib import contextmanager

from fastapi import APIRouter, HTTPException

from app.application.shifts.booking import BookingService
from app.domain.shifts.booking import (
    Actor,
    BookingError,
    ConfirmationRequiredError,
    ConflictError,
    ForbiddenError,
    InvalidSelectionError,
    Selection,
)
from app.infrastructure.db.access import access
from app.infrastructure.db.booking import SqlBookingStore
from app.presentation.booking import present
from app.web_access import employee_dependency

router = APIRouter(prefix="/api/shifts")
service = BookingService()
STATUS = {ForbiddenError: 403, InvalidSelectionError: 422, ConflictError: 409, ConfirmationRequiredError: 412}


@contextmanager
def http_errors():
    try:
        yield
    except BookingError as error:
        raise HTTPException(STATUS[type(error)], str(error) or None) from error


async def actor_for(db, worker):
    rights = await access(db, worker)
    return Actor(worker.id, worker.full_name, rights["can_take_shifts"], rights["can_manage_roles"])


@router.get("")
async def options(employee=employee_dependency):
    db, worker = employee
    actor = await actor_for(db, worker)
    with http_errors():
        return present(actor, *await service.options(SqlBookingStore(db), actor))


@router.post("")
async def change(data: Selection, employee=employee_dependency):
    db, worker = employee
    actor = await actor_for(db, worker)
    with http_errors():
        await service.change(SqlBookingStore(db), actor, data)
    return {"ok": True}
