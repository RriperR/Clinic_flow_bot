"""One-time, read-only Sheets snapshot into an empty local preview database."""

import asyncio
import os
from collections import defaultdict
from datetime import datetime

from app.application.admin.sync_use_case import parse_schedule
from app.application.directory import replace_roles
from app.application.registration.phone import normalize_phone
from app.config import SheetsSettings
from app.domain.shifts.value_objects import finished_slot, SHIFT_HOURS
from app.infrastructure.db.models import (
    Account,
    AdminUser,
    async_session,
    LoginIdentity,
    Shift,
    ShiftPlan,
    Worker,
)
from app.infrastructure.db.positions import roster
from app.infrastructure.db.staff_store import SqlStaffStore
from app.infrastructure.db.sterilization import schedule_rooms
from app.infrastructure.sheets.gateway import SheetsGateway
from app.presentation.jobs import Job
from app.text_utils import name_key as key
from sqlalchemy import select, text
from tools.demo_profiles import PROFILES

DATABASE = "clinic_flow_preview"


def group_staff(rows):
    groups = defaultdict(list)
    by_alias = {}
    for i, row in enumerate(rows, 2):
        alias, name, _, chat, speciality, phone, _, kind, _, fired = [
            str(cell).strip() for cell in (list(row) + [""] * 10)[:10]
        ]
        if not alias or key(alias) == "n" or key(fired) in {"true", "истина"}:
            continue
        if key(speciality) in {"стерилизация", "разработчик"}:
            continue
        role = {"Врач": "doctor", "Ассист": "assistant"}.get(kind)
        if not role or not name or key(alias) in by_alias:
            raise ValueError(f"Проверьте строку справочника {i}")
        number = normalize_phone(phone)
        identity = (key(name), number, chat) if number and chat else (i,)
        person = by_alias[key(alias)] = identity
        groups[person].append((name, Job(role=role, speciality=speciality, alias=alias)))
    return groups, by_alias


def assignments(rows, by_alias, now):
    for row in rows:
        if row.type not in SHIFT_HOURS or finished_slot(row.date, row.type, now):
            continue
        doc = by_alias.get(key(row.doctor_alias))
        assistant = by_alias.get(key(row.assistant_alias))
        if (not row.sterilization and (doc is None or doc == assistant)) or (row.assistant_alias and assistant is None):
            continue
        yield row, doc, assistant


async def populate():
    config = SheetsSettings()
    if (
        os.getenv("APP_ENV") != "development"
        or os.getenv("DB_HOST") != "db"
        or os.getenv("DB_NAME") != DATABASE
        or config.main_table
        or not config.schedule_table
    ):
        raise SystemExit("Требуется отдельная локальная база предпросмотра и только источник графика")
    gateway = SheetsGateway(config)
    raw = gateway.schedule.worksheet("Список сотрудников").get("A:J")
    if raw[0][:2] != ["Имя", "ФИО"] or raw[0][7:10] != ["Врач/Ассист", "Нет в расписании", "Уволен"]:
        raise ValueError("Проверьте формат справочника")
    groups, by_alias = group_staff(raw[1:])
    skipped = []
    rows = parse_schedule(gateway.read_shifts(), skipped)
    slots = {key(j.alias): j.role for entries in groups.values() for _, j in entries}
    plans = [
        (r, d, a)
        for r, d, a in assignments(rows, by_alias, datetime.now())
        if (r.sterilization or slots[key(r.doctor_alias)] == "doctor")
        and (not a or slots[key(r.assistant_alias)] == "assistant")
    ]
    roles = {k: {j.role for _, j in v} for k, v in groups.items()}
    candidates = [(r, d, a) for r, d, a in plans if d and a and roles[d] == {"doctor"} and roles[a] == {"assistant"}]
    _, doc, assistant = min(candidates, key=lambda x: (x[0].date, x[0].type != "morning"))
    previews = {doc: -304, assistant: -303}
    async with async_session.begin() as db:
        if await db.scalar(text("select current_database()")) != DATABASE:
            raise ValueError("Unexpected database")
        if await db.scalar(select(Worker.id)) is not None or await db.scalar(select(Shift.id)) is not None:
            raise ValueError("База должна быть пустой")
        for i, (person, records) in enumerate(groups.items(), 1):
            wid = previews.get(person)
            worker = Worker(
                id=wid,
                full_name=records[0][0],
                phone=f"700001{i:05d}",
                speciality=records[0][1].speciality,
                chat_id=f"demo{wid}" if wid else None,
            )
            db.add(worker)
            await db.flush()
            await replace_roles(SqlStaffStore(db), worker.id, roles[person], [j for _, j in records])
        for wid, (name, label, assigned) in PROFILES.items():
            if wid not in previews.values():
                db.add(Worker(id=wid, full_name=name, chat_id=f"demo{wid}", phone=f"70000000{-wid}", speciality=label))
                await db.flush()
                await replace_roles(SqlStaffStore(db), wid, set(assigned))
            if wid == -301:
                db.add(AdminUser(worker_id=wid, chat_id=f"demo{wid}"))
            account = Account(worker_id=wid)
            db.add(account)
            await db.flush()
            worker = await db.get(Worker, wid)
            db.add(LoginIdentity(account_id=account.id, provider="demo", subject=str(wid), phone=worker.phone))
        positions = {alias.key: (a, w) for a, alias, w in await roster(db) if alias}
        room_ids = await schedule_rooms(db)
        for row, _, planned in plans:
            if row.sterilization and key(row.cabinet) not in room_ids:
                skipped.append(row.date)
                continue
            doctor, w = (None, None) if row.sterilization else positions[key(row.doctor_alias)]
            a, other = positions[key(row.assistant_alias)] if planned else (None, None)
            db.add(
                Shift(
                    date=row.date,
                    type=row.type,
                    doctor_name=w.full_name if w else "Стерилизационная",
                    scheduled_assistant_name=other.full_name if other else None,
                    speciality=row.speciality,
                    cabinet=row.cabinet,
                    cabinet_id=room_ids[key(row.cabinet)] if row.sterilization else None,
                    from_schedule=True,
                    plan=ShiftPlan(
                        doctor_position=doctor.id if doctor else None, assistant_position=a.id if a else None
                    ),
                )
            )
    print("workers", len(groups), "positions", len(positions), "plans", len(plans), "invalid", len(skipped))


if __name__ == "__main__":
    asyncio.run(populate())
