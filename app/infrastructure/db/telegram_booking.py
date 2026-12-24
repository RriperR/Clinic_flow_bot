from contextlib import asynccontextmanager

from sqlalchemy import select

from app.domain.shifts.booking import Actor, ForbiddenError
from app.domain.workers.roles import can_take_shifts
from app.infrastructure.db.booking import SqlBookingStore
from app.infrastructure.db.models import async_session, Worker
from app.infrastructure.db.positions import positions


@asynccontextmanager
async def telegram_booking(chat_id: int):
    async with async_session() as db:
        workers = (await db.scalars(select(Worker).where(Worker.chat_id == str(chat_id)).limit(2))).all()
        if len(workers) != 1 or not workers[0].active_employee:
            raise ForbiddenError
        worker = workers[0]
        roles = await positions(db, worker.id)
        yield SqlBookingStore(db, "telegram"), Actor(worker.id, worker.full_name, can_take_shifts(roles))
