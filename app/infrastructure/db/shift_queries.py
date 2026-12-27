"""SQL counterparts of Shift.doctor_id and Shift.planned_id, including historical records."""

from sqlalchemy import case, or_, select
from sqlalchemy.orm import aliased

from app.infrastructure.db.models import Appointment, Shift, ShiftPlan, ShiftSession


def employee_shifts(worker_id, *, actual=False, planned=False, doctor=False):
    stmt = select(Shift)
    match = [Shift.assistant_id == worker_id] if actual else []
    if planned or doctor:
        stmt = stmt.outerjoin(ShiftPlan, ShiftPlan.shift_id == Shift.id)
    if planned:
        assistant = aliased(Appointment)
        stmt = stmt.outerjoin(assistant, assistant.id == ShiftPlan.assistant_position)
        match.append(
            case((ShiftPlan.shift_id.is_not(None), assistant.worker_id), else_=Shift.legacy_planned_id) == worker_id
        )
    if doctor:
        physician = aliased(Appointment)
        stmt = stmt.outerjoin(ShiftSession, ShiftSession.id == Shift.session_id).outerjoin(
            physician, physician.id == ShiftPlan.doctor_position
        )
        match.append(
            case(
                (ShiftSession.id.is_not(None), ShiftSession.doctor_id),
                (ShiftPlan.shift_id.is_not(None), physician.worker_id),
                else_=Shift.legacy_doctor_id,
            )
            == worker_id
        )
    return stmt.where(or_(*match))


def participants(shifts):
    return {i for row in shifts for i in (row.doctor_id, row.assistant_id, row.planned_id) if i is not None}
