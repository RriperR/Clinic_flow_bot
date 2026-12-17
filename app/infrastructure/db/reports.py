from datetime import date, timedelta

from sqlalchemy import select

from app.application.reports.actual import actual_reports, PERIODS
from app.infrastructure.db.models import async_session, Shift, Worker


async def reports_for_staff(db):
    today = date.today()
    workers = await db.execute(select(Worker.id, Worker.full_name))
    shifts = await db.scalars(
        select(Shift).where(
            Shift.date >= today - timedelta(days=max(PERIODS.values())),
            Shift.date < today,
            Shift.assistant_id.is_not(None),
        )
    )
    return actual_reports(workers, shifts, today)


async def worker_stats(worker_id: int) -> dict[str, int]:
    async with async_session() as db:
        return (await reports_for_staff(db))[worker_id]
