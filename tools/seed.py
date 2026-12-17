"""Seed one synthetic worker and three shifts in the development database."""

import argparse
import asyncio
import os
from datetime import date, timedelta

from app.application.registration.phone import normalize_phone
from app.domain.workers.roles import MAIN_BRANCH, Position
from app.infrastructure.db.models import async_session, Shift, Worker, WorkerRole

# Negative IDs never collide with the normal PostgreSQL sequences.
WORKER_ID = -1


async def seed(own_phone: bool):
    if os.getenv("APP_ENV") != "development":
        raise SystemExit("Seed is available only in development")
    phone = normalize_phone(input("Номер вашего Telegram (+7…): ")) if own_phone else None
    if own_phone and not phone:
        raise SystemExit("Проверьте номер")
    async with async_session.begin() as db:
        worker = await db.get(Worker, WORKER_ID)
        if not worker:
            worker = Worker(
                id=WORKER_ID, full_name="Анна Соколова", phone="70000000001",
                speciality="Ассистент", shifts_week=4, shifts_month=14,
            )
            db.add(worker)
            await db.flush()
            db.add(WorkerRole(worker_id=worker.id, branch_id=MAIN_BRANCH, role=Position.ASSISTANT))
        if phone and phone != worker.phone:
            if worker.chat_id:
                raise SystemExit("У сотрудника уже есть привязка Telegram")
            worker.phone = phone
        for i, doctor in enumerate(["Ирина Орлова", "Олег Миронов", "Лилия Волкова"]):
            await db.merge(Shift(
                id=-(i + 1), assistant_id=worker.id, assistant_name=worker.full_name,
                date=date.today() + timedelta(days=i), type="evening" if i == 1 else "morning",
                doctor_name=doctor, cabinet=("3", "5", "2")[i], manual=False,
            ))
    print("Тестовый сотрудник и три смены готовы.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--phone", action="store_true", help="Запросить реальный номер для регистрации через /start")
    asyncio.run(seed(parser.parse_args().phone))
