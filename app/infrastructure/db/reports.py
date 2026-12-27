from datetime import date

from sqlalchemy import and_, or_, select

from app.application.reports.actual import actual_reports, contributions, period_starts
from app.infrastructure.db.models import async_session, Shift, Worker
from app.infrastructure.db.sterilization import rooms


async def report_data(db, start, end, *, doctor=False):
    source = Shift.assistant_id.is_not(None)
    if doctor:
        # Migration 0004 marked imports only from the migration day onward.
        legacy_import = and_(
            Shift.id > 0,
            Shift.legacy_doctor_id.is_not(None),
            Shift.manual.is_(False),
            Shift.speciality.is_not(None),
            Shift.cabinet.is_not(None),
            ~Shift.plan.has(),
        )
        source = or_(Shift.from_schedule, legacy_import)
    workers = dict((await db.execute(select(Worker.id, Worker.full_name))).all())
    shifts = await db.scalars(
        select(Shift).where(Shift.date.between(start, end), source).order_by(Shift.date.desc(), Shift.type, Shift.id)
    )
    return workers, shifts


async def reports_for_staff(db):
    today = date.today()
    workers, shifts = await report_data(db, min(period_starts(today).values()), today)
    return actual_reports(workers, shifts, today)


async def report_details(db, worker_id, start, end, doctor=False):
    workers, shifts = await report_data(db, start, end, doctor=doctor)
    if doctor:
        return [
            dict(
                id=row.id,
                day=row.date,
                type=row.type,
                room=row.room_label,
                actual=workers.get(row.assistant_id) or row.assistant_name,
                metrics=["shifts"],
            )
            for row in shifts
            if row.doctor_id == worker_id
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
            actual=workers[row.assistant_id] or row.assistant_name,
            metrics=metrics,
            manual=bool(row.manual),
        )
        for key, row, metrics in contributions(workers, shifts, start, end)
        if key == worker_id
    ]


async def worker_stats(worker_id: int) -> dict[str, int]:
    async with async_session() as db:
        return (await reports_for_staff(db))[worker_id]
