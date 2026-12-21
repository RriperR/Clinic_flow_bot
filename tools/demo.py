"""Local role preview. This module is only copied into the development image."""

import asyncio
import os
import secrets
import time
from contextlib import asynccontextmanager
from datetime import date, timedelta

from app.domain.workers.roles import MAIN_BRANCH
from app.infrastructure.db.models import (
    Account,
    AdminUser,
    async_session,
    Attempt,
    Cabinet,
    LoginIdentity,
    Pair,
    Quiz,
    Shift,
    SterilizationRoom,
    Survey,
    WebSession,
    Worker,
    WorkerRole,
)
from app.infrastructure.db.positions import save_jobs
from app.infrastructure.db.sterilization import rooms
from app.web_auth import current_employee, session_hash
from fastapi import HTTPException, Request, Response
from sqlalchemy import delete, select

COOKIE = "__Host-clinic-preview" if os.getenv("DB_NAME") == "clinic_flow_preview" else "__Host-clinic-demo"
PROFILES = {
    -301: ("Марина Лебедева", "Администратор", []),
    -302: ("Елена Белова", "Старшая медсестра", ["head_nurse"]),
    -303: ("Дарья Крылова", "Ассистент", ["assistant"]),
    -304: ("Алексей Воронов", "Врач", ["doctor"]),
}


def enabled():
    return (
        os.getenv("APP_ENV") == "development"
        and os.getenv("LOCAL_DEMO") == "1"
        and not any(os.getenv(k) for k in ("TABLE", "GOOGLE_BOT_SPREADSHEET_ID", "GOOGLE_SCHEDULE_SPREADSHEET_ID"))
    )


def local(request):
    return enabled() and request.url.hostname in {"localhost", "127.0.0.1", "::1"}


async def identity_for(db, key):
    if key not in PROFILES:
        return None
    return (
        await db.execute(
            select(LoginIdentity, Worker)
            .join(Account, Account.id == LoginIdentity.account_id)
            .join(Worker, Worker.id == Account.worker_id)
            .where(
                Worker.id == key,
                Worker.is_active.is_(True),
                Account.blocked.is_(False),
                LoginIdentity.provider == "demo",
                LoginIdentity.subject == str(key),
                Worker.chat_id == f"demo{key}",
            )
        )
    ).one_or_none()


async def preview_employee(request: Request):
    token = request.cookies.get(COOKIE)
    if not token or not local(request):
        async with asynccontextmanager(current_employee)(request) as employee:
            yield employee
        return
    async with async_session() as db:
        session = await db.get(WebSession, session_hash(token))
        if session and session.expires > time.time():
            identity = await db.get(LoginIdentity, session.identity_id)
            if identity and identity.provider == "demo":
                row = await identity_for(db, int(identity.subject))
                if row and row[0].id == identity.id:
                    yield db, row[1]
                    return
    raise HTTPException(401)


def install(app):
    if not enabled():
        return
    app.dependency_overrides[current_employee] = preview_employee

    @app.get("/api/demo")
    async def profiles(request: Request):
        if not local(request):
            raise HTTPException(404)
        async with async_session() as db:
            rows = []
            token = request.cookies.get(COOKIE)
            session = await db.get(WebSession, session_hash(token)) if token else None
            for key, (_, label, _) in PROFILES.items():
                row = await identity_for(db, key)
                if row:
                    rows.append(
                        dict(
                            id=key,
                            name=row[1].full_name,
                            label=label,
                            active=bool(session and session.identity_id == row[0].id),
                        )
                    )
            return dict(rows=rows, preview=bool(token))

    @app.post("/api/demo/{key}")
    async def switch(key: int, request: Request, response: Response):
        if not local(request):
            raise HTTPException(404)
        async with async_session.begin() as db:
            old = request.cookies.get(COOKIE)
            if old:
                await db.execute(delete(WebSession).where(WebSession.digest == session_hash(old)))
            if key == 0:
                response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict")
            else:
                row = await identity_for(db, key)
                if not row:
                    raise HTTPException(404)
                token = secrets.token_urlsafe(32)
                db.add(WebSession(digest=session_hash(token), identity_id=row[0].id, expires=int(time.time()) + 86400))
                response.set_cookie(COOKIE, token, max_age=86400, secure=True, httponly=True, samesite="strict")
        return {"ok": True}


async def demo_rooms(db):
    available = await rooms(db)
    # Older demo databases had a second cabinet under the same name as the bot's default.
    main = next((i for i, name in available.items() if i != -202 and name == "Стерилизационная"), None)
    if main is None:
        return []
    second = await db.get(Cabinet, -202)
    if second is None:
        second = Cabinet(id=-202, name="Стерилизационная №2 · демо")
        db.add(second)
        await db.flush()
        db.add(SterilizationRoom(cabinet_id=second.id))
    elif second.name == "Стерилизационная":
        second.name = "Стерилизационная №2 · демо"
    await db.flush()
    available = await rooms(db)
    return [(i, available[i], label) for i, label in [(main, "А1"), (main, "А2"), (-202, "Б")] if i in available]


async def seed():
    if not enabled():
        raise SystemExit("Только локальная разработка с LOCAL_DEMO=1 и пустым TABLE")
    from tools.seed import workflows

    await workflows()
    async with async_session.begin() as db:
        for key, (name, label, roles) in PROFILES.items():
            employee = await db.get(Worker, key)
            if employee:
                if employee.chat_id != f"demo{key}":
                    raise SystemExit("ID уже используется")
                continue
            phone = f"70000000{-key}"
            db.add(Worker(id=key, full_name=name, speciality=label, chat_id=f"demo{key}", phone=phone))
            await db.flush()
            db.add_all(WorkerRole(worker_id=key, branch_id=MAIN_BRANCH, role=role) for role in roles)
            await save_jobs(db, key, set(roles), None)
            if key == -301:
                db.add(AdminUser(id=key, chat_id=f"demo{key}"))
            account = Account(worker_id=key)
            db.add(account)
            await db.flush()
            db.add(LoginIdentity(account_id=account.id, provider="demo", subject=str(key), phone=phone))

        async def create(row):
            if not await db.get(type(row), row.id):
                db.add(row)

        cabinets = await demo_rooms(db)
        doctor, assistant, nurse = (PROFILES[k][0] for k in (-304, -303, -302))
        for offset in range(-28, 4):
            day = date.today() + timedelta(days=offset)
            if offset < 0 and day.weekday() == 6:
                continue
            for n, slot in enumerate(["morning", "evening"]):
                if offset >= 0:
                    for index, (room_id, name, label) in enumerate(cabinets):
                        await create(
                            Shift(
                                id=-10 * day.toordinal() - 2 - n * 3 - index,
                                date=day,
                                type=slot,
                                cabinet_id=room_id,
                                doctor_name=name,
                                cabinet=label,
                                speciality="Стерилизация",
                            )
                        )
                actual = None if offset >= 0 else (-303 if (day.toordinal() + n) % 3 else -302)
                planned = assistant if n == 0 else nurse
                manual = bool(actual and (day.toordinal() + n) % 7 == 0)
                await create(
                    Shift(
                        id=-10 * day.toordinal() - n,
                        date=day,
                        type=slot,
                        legacy_doctor_id=-304,
                        legacy_planned_id=None if manual else (-303 if n == 0 else -302),
                        doctor_name=doctor,
                        cabinet="3",
                        assistant_id=actual,
                        manual=manual,
                        scheduled_assistant_name=None if manual else planned,
                        assistant_name=PROFILES[actual][0] if actual else None,
                    )
                )
        title = "Работа с ассистентом · демо"
        await create(
            Survey(
                id=-304,
                speciality=title,
                question1="Как был подготовлен кабинет?",
                question1_type="int",
                question2="Оцените взаимодействие на приёме",
                question2_type="int",
                question3="Насколько слаженно прошла смена?",
                question3_type="int",
                question4="Что особенно помогло?",
                question4_type="text",
                question5="Что стоит изменить?",
                question5_type="text",
            )
        )
        for offset in range(4):
            day = date.today() + timedelta(days=offset)
            for n, (subject_id, target_id, survey) in enumerate(
                [
                    (-304, -303, title),
                    (-303, -304, "Совместная работа с врачом · демо"),
                    (-302, -304, "Совместная работа с врачом · демо"),
                ]
            ):
                await create(
                    Pair(
                        id=-10 * day.toordinal() - n,
                        date=day,
                        subject_id=subject_id,
                        object_id=target_id,
                        subject=PROFILES[subject_id][0],
                        object=PROFILES[target_id][0],
                        survey=survey,
                    )
                )
        await create(
            Quiz(
                id=-301,
                creator_id=-302,
                title="Перемещение инструментов · демо",
                questions=[
                    dict(
                        text="Куда отправляют набор из кабинета?",
                        options=["В соседний кабинет", "В стерилизационную"],
                        correct=1,
                    ),
                    dict(text="Какие снимки нужны?", options=["До и после", "Только после"], correct=0),
                    dict(text="Куда возвращают набор?", options=["В любой кабинет", "В исходный кабинет"], correct=1),
                ],
            )
        )
        await db.flush()
        for key in (-303, -304, -302):
            complete = key == -302
            await create(
                Attempt(
                    id=key,
                    quiz_id=-301,
                    worker_id=key,
                    answers=[1, 0, 0] if complete else [None] * 3,
                    score=2 if complete else None,
                    version=int(complete),
                )
            )
    print("Четыре демо-профиля готовы")


if __name__ == "__main__":
    asyncio.run(seed())
