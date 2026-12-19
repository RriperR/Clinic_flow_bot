from datetime import date

from sqlalchemy import select

from app.application.reports.actual import actual_reports, contributions, period_starts
from app.infrastructure.db.models import async_session, Shift, Worker


async def report_data(db, start, end):
    workers = dict((await db.execute(select(Worker.id, Worker.full_name))).all())
    shifts = await db.scalars(
        select(Shift).where(Shift.date.between(start, end), Shift.assistant_id.is_not(None))
        .order_by(Shift.date.desc(), Shift.type, Shift.id)
    )
    return workers, shifts


async def reports_for_staff(db):
    today = date.today()
    workers, shifts = await report_data(db, min(period_starts(today).values()), today)
    return actual_reports(workers, shifts, today)


async def report_details(db, worker_id, start, end):
    workers, shifts = await report_data(db, start, end)
    return [
        dict(id=row.id, day=row.date, type=row.type, doctor=row.doctor_name, room=row.cabinet,
             doctor_id=row.plan.doctor.worker_id if row.plan else None, speciality=row.speciality,
             planned=row.scheduled_assistant_name, actual=row.assistant_name or workers[row.assistant_id],
             metrics=metrics, manual=bool(row.manual))
        for key, row, metrics in contributions(workers, shifts, start, end)
        if key == worker_id
    ]


async def worker_stats(worker_id: int) -> dict[str, int]:
    async with async_session() as db:
        return (await reports_for_staff(db))[worker_id]
