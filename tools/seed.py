"""Seed one synthetic worker and three shifts in the development database."""

import argparse
import asyncio
import os
from datetime import date, timedelta

from app.application.registration.phone import normalize_phone
from app.domain.workers.roles import MAIN_BRANCH, Position
from app.infrastructure.db.models import (
    Appointment,
    async_session,
    Cabinet,
    Instrument,
    KnowledgeItem,
    KnowledgeManipulation,
    KnowledgeSection,
    Pair,
    Shift,
    Survey,
    Worker,
)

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
                id=WORKER_ID,
                full_name="Анна Соколова",
                phone="70000000001",
                speciality="Ассистент",
                shifts_week=4,
                shifts_month=14,
            )
            db.add(worker)
            await db.flush()
            db.add(Appointment(worker_id=worker.id, branch_id=MAIN_BRANCH, role=Position.ASSISTANT))
        if phone and phone != worker.phone:
            if worker.chat_id:
                raise SystemExit("У сотрудника уже есть привязка Telegram")
            worker.phone = phone
        for i, doctor in enumerate(["Ирина Орлова", "Олег Миронов", "Лилия Волкова"]):
            doctor_id = -210 - i
            if not await db.get(Worker, doctor_id):
                db.add(Worker(id=doctor_id, full_name=doctor))
                await db.flush()
            await db.merge(
                Shift(
                    legacy_doctor_id=doctor_id,
                    id=-(i + 1),
                    assistant_id=worker.id,
                    assistant_name=worker.full_name,
                    date=date.today() + timedelta(days=i),
                    type="evening" if i == 1 else "morning",
                    doctor_name=doctor,
                    cabinet=("3", "5", "2")[i],
                    manual=False,
                )
            )
    print("Тестовый сотрудник и три смены готовы.")


async def workflows():
    if os.getenv("APP_ENV") != "development":
        raise SystemExit("Seed is available only in development")
    async with async_session.begin() as db:
        worker = await db.get(Worker, WORKER_ID)
        if not worker:
            raise SystemExit("Сначала запустите tools.seed")
        if not await db.get(Worker, -210):
            db.add(Worker(id=-210, full_name="Ирина Орлова"))
            await db.flush()
        title = "Совместная работа с врачом · демо"
        rows = [
            Cabinet(id=-201, name="Кабинет 3"),
            Instrument(id=-201, name="Набор № 3 · демо", cabinet_id=-201),
            KnowledgeSection(id=-201, title="Работа в приложении"),
            KnowledgeManipulation(id=-201, section_id=-201, title="Перемещение инструментов"),
            KnowledgeItem(
                id=-201,
                manipulation_id=-201,
                text="На главной откройте «Инструменты». Выберите набор, добавьте фотографии до и после "
                "перемещения и подтвердите. Из стерилизационной набор возвращается в исходный кабинет.",
            ),
            Survey(
                id=-201,
                speciality=title,
                question1="Насколько понятными были просьбы врача?",
                question1_type="int",
                question2="Как вы оцените взаимодействие во время приёма?",
                question2_type="int",
                question3="Насколько комфортно было работать вместе?",
                question3_type="int",
                question4="Что получилось особенно хорошо?",
                question4_type="text",
                question5="Что можно улучшить?",
                question5_type="text",
            ),
        ]
        for offset in range(2):
            day = date.today() + timedelta(days=offset)
            rows.append(
                Pair(
                    id=-day.toordinal(),
                    subject_id=worker.id,
                    object_id=-210,
                    subject=worker.full_name,
                    object="Ирина Орлова",
                    survey=title,
                    date=day,
                    weekday=day.strftime("%A"),
                )
            )
        for row in rows:
            if not await db.get(type(row), row.id):
                db.add(row)
    print("Демо готово. Анкеты на сегодня и завтра, набор инструментов и статья.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--phone", action="store_true", help="Запросить реальный номер для регистрации через /start")
    parser.add_argument("--workflows", action="store_true", help="Добавить анкеты, инструменты и статью")
    args = parser.parse_args()
    asyncio.run(workflows() if args.workflows else seed(args.phone))
