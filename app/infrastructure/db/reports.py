from datetime import date

from sqlalchemy import select

from app.application.reports.actual import actual_reports, contributions, period_starts
from app.infrastructure.db.models import async_session, Shift, Worker
from app.infrastructure.db.shift_queries import employee_shifts, participants
from app.infrastructure.db.sterilization import rooms


async def report_data(db, start, end, *, worker_id=None, doctor=False):
    stmt = select(Shift)
    people = select(Worker.id, Worker.full_name)
    if worker_id is not None:
        stmt = employee_shifts(worker_id, actual=not doctor, planned=not doctor, doctor=doctor)
    source = Shift.from_schedule if doctor else Shift.assistant_id.is_not(None)
    stmt = stmt.where(Shift.date.between(start, end), source).order_by(Shift.date.desc(), Shift.type, Shift.id)
    shifts = (await db.scalars(stmt)).all()
    if worker_id is not None:
        people = people.where(Worker.id.in_(participants(shifts) | {worker_id}))
    return dict((await db.execute(people)).all()), shifts


async def personal_report(db, worker_id):
    today = date.today()
    workers, shifts = await report_data(db, min(period_starts(today).values()), today, worker_id=worker_id)
    return actual_reports(workers, shifts, today)[worker_id]


async def report_details(db, worker_id, start, end, doctor=False):
    workers, shifts = await report_data(db, start, end, worker_id=worker_id, doctor=doctor)
    if doctor:
        return [
            dict(
                id=row.id,
                day=row.date,
                type=row.type,
                room=row.room_label,
                actual=workers.get(row.assistant_id) or row.assistant_name,
                assistant_required=row.assistant_required,
            )
            for row in shifts
        ]
    cabinets = await rooms(db, active=False)
    return [
        dict(
            id=row.id,
            day=row.date,
            type=row.type,
            doctor=cabinets.get(row.cabinet_id) or workers.get(row.doctor_id) or row.doctor_name,
            room=row.room_label,
            doctor_id=row.doctor_id,
            speciality=row.speciality,
            planned=workers.get(row.planned_id) or row.scheduled_assistant_name,
            assistant_required=row.assistant_required,
            actual=workers[row.assistant_id] or row.assistant_name,
            metrics=metrics,
            manual=bool(row.manual),
        )
        for key, row, metrics in contributions(workers, shifts, start, end)
        if key == worker_id
    ]


async def worker_stats(worker_id: int) -> dict[str, int]:
    async with async_session() as db:
        return await personal_report(db, worker_id)
