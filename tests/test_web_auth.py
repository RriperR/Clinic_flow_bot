import asyncio
from datetime import date, timedelta

import httpx
from app import web_auth
from app.application.directory import upcoming
from app.application.registration.use_case import RegistrationService
from app.infrastructure.db import repositories
from app.infrastructure.db.models import Account, AdminUser, Base, Shift, Worker
from app.infrastructure.db.staff_store import SqlStaffStore
from app.web import app
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


def test_web_login(monkeypatch):
    asyncio.run(login_scenario(monkeypatch))


async def login_scenario(monkeypatch):
    monkeypatch.setenv("ADMIN_CHAT_IDS", "")
    engine = create_async_engine("sqlite+aiosqlite://")
    sessions = async_sessionmaker(engine)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    monkeypatch.setattr(web_auth, "async_session", sessions)
    monkeypatch.setattr(repositories, "async_session", sessions)
    repo = repositories.SqlAlchemyWorkerRepository()
    monkeypatch.setattr(web_auth, "TOKEN", "fake")
    sent = []

    async def send(chat, code):
        sent.append((chat, code))

    monkeypatch.setattr(web_auth, "deliver", send)
    number = "79001234567"
    async with sessions.begin() as db:
        db.add(Worker(id=1, full_name="Тест", phone=None, chat_id="42"))
    registration = RegistrationService(repo)
    assert await registration.register_phone(42, "8 (900) 123-45-67")
    async with sessions() as db:
        assert (await db.get(Worker, 1)).phone == number
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://clinic.test/api/auth/"
    ) as client:
        assert (await client.post("request", json={"phone": number})).status_code == 403
        assert (await client.get("me")).status_code == 401
        assert (await client.get("/api/preview")).status_code == 404
        client.headers["X-Clinic-Flow"] = "1"

        async def request_code():
            result = await client.post("request", json={"phone": number})
            assert result.status_code == 200
            return result.json()["challenge"]

        async with sessions.begin() as db:
            db.add(Worker(id=3, phone="79009999999"))
            db.add(Shift(id=1, assistant_id=1, date=date.today(), doctor_name="Свой"))
            db.add(Shift(id=2, assistant_id=3, date=date.today(), doctor_name="Чужой"))
            db.add(Shift(id=3, assistant_id=1, date=date.today() - timedelta(days=1), doctor_name="Вчера"))
        assert await repo.bind_phone(number, "41") is None
        assert await repo.bind_phone("79009999999", "42") is None
        assert await repo.bind_phone("79009999999", "44") == 3
        assert await repo.bind_phone("79009999999", "45") is None
        await client.post("request", json={"phone": "79000000000"})
        assert not sent
        challenge = await request_code()
        await request_code()
        assert len(sent) == 1 and sent[0][0] == "42"

        async with sessions.begin() as db:
            assert await db.scalar(select(Account)) is None

        async def verify(code):
            return (await client.post("verify", json={"challenge": challenge, "code": code})).status_code

        assert await verify(sent[-1][1]) == 200
        assert await verify(sent[-1][1]) == 401
        profile = await client.get("me")
        assert profile.headers["cache-control"] == "no-store"
        assert profile.json()["name"] == "Тест"
        assert [shift["doctor"] for shift in profile.json()["shifts"]] == ["Свой"]
        assert not {"phone", "chat_id"} & profile.json().keys()
        assert "report" not in profile.json()
        assert profile.json()["week"] == 1 + int(date.today().weekday() > 0)
        url = "https://clinic.test/api/staff/report"
        params = {"start": str(date.today()), "end": str(date.today())}
        details = (await client.get(url, params=params)).json()
        assert [row["id"] for row in details["rows"]] == [1]
        assert (await client.get(url, params={"worker_id": 3})).status_code == 403
        assert (await client.get(url, params={"start": "2026-03-01", "end": "2026-02-01"})).status_code == 422
        quizzes = "https://clinic.test/api/quizzes"
        knowledge = "https://clinic.test/api/knowledge"
        launch = {
            "title": "Проверка",
            "workers": [1, 3],
            "questions": [{"text": "Вопрос", "options": ["А", "Б"], "correct": 1}],
        }
        assert (await client.post(quizzes, json=launch)).status_code == 403
        assert (await client.get(quizzes + "/results")).status_code == 403
        assert (await client.post(knowledge + "/sections", json={"title": "Тест"})).status_code == 403
        team = "https://clinic.test/api/staff"
        roles = {"roles": ["assistant", "head_nurse"]}
        assert (await client.get(team)).status_code == 403
        assert (await client.get(team + "/directory")).status_code == 403
        assert (await client.get("https://clinic.test/api/shifts")).status_code == 403
        assert (await client.post(team + "/1/roles", json=roles)).status_code == 403
        async with sessions.begin() as db:
            db.add(AdminUser(id=1, chat_id="42"))
        assert (await client.post(team + "/1/roles", json={"roles": ["admin"]})).status_code == 422
        assert (await client.post(team + "/1/roles", json=roles)).status_code == 200
        async with sessions.begin() as db:
            await db.delete(await db.get(AdminUser, 1))
        nurse = (await client.get("me")).json()
        other = (await client.get(url, params={**params, "worker_id": 3})).json()
        assert [row["id"] for row in other["rows"]] == [2]
        assert nurse["roles"] == ["head_nurse"]
        assert nurse["can_take_shifts"] and nurse["can_view_team"] and not nurse["can_manage_roles"]
        assert (await client.post(team + "/3/roles", json=roles)).status_code == 403
        assert (await client.post(knowledge + "/sections", json={"title": "Тест"})).status_code == 200
        articles = knowledge + "/articles"
        article = {"title": "Статья", "section_id": 1, "items": [{"text": "Текст"}]}
        assert (await client.post(articles, json=article)).status_code == 200
        saved = (await client.get(articles + "/1")).json()
        saved["title"] = "Новая версия"
        assert (await client.post(articles, json=saved)).status_code == 200
        assert (await client.post(articles, json=saved)).status_code == 409
        assert (await client.post(quizzes, json=launch)).status_code == 200
        (attempt,) = (await client.get(quizzes)).json()
        assert "correct" not in attempt["questions"][0]
        mine = quizzes + "/" + str(attempt["id"])
        other = next(r for r in (await client.get(quizzes + "/results")).json() if r["id"] != attempt["id"])
        draft = {"answers": [None], "finish": False, "version": 0}
        assert (await client.post(quizzes + "/" + str(other["id"]), json=draft)).status_code == 404
        assert (await client.post(mine, json={**draft, "finish": True})).status_code == 422
        assert (await client.post(mine, json=draft)).status_code == 200
        assert (await client.post(mine, json=draft)).status_code == 409
        final = {"answers": [0], "finish": True, "version": 1}
        assert (await client.post(mine, json=final)).status_code == 200
        assert (await client.post(mine, json={**final, "version": 2, "answers": [1]})).status_code == 409
        assert (await client.get(quizzes)).json()[0]["done"]
        results = (await client.get(quizzes + "/results")).json()
        assert next(r for r in results if r["id"] == attempt["id"])["score"] == 0
        item = {"name": "Врач", "phone": "+79000000123", "roles": ["doctor"]}
        directory = team + "/directory"
        assert (await client.post(directory, json={**item, **roles})).status_code == 403
        assert (await client.post(directory, json=item)).status_code == 200
        assert (await client.post(directory, json=item)).status_code == 409
        listing = (await client.get(directory)).json()
        new_id = next(row["id"] for row in listing if row["name"] == "Врач")
        url = f"{directory}/{new_id}"
        assert (await client.post(url, json={**item, "name": "Врач 2", "version": 1})).status_code == 200
        missing = {**item, "version": 2, "phone": None, "name": "Исправленное имя"}
        assert (await client.post(directory, json=missing)).status_code == 422
        assert (await client.post(url, json=missing)).status_code == 422
        async with sessions.begin() as db:
            worker = await db.get(Worker, new_id)
            worker.phone = None
            worker.chat_id = "77"
        assert (await client.post(url, json=missing)).status_code == 200
        async with sessions.begin() as db:
            worker = await db.get(Worker, new_id)
            assert worker.full_name == missing["name"] and worker.chat_id == "77" and worker.phone is None
        assert (await client.post(url, json={**missing, "phone": "123"})).status_code == 422
        assert (await client.post(url, json={**missing, "version": 3, "phone": number})).status_code == 409
        assert (await client.post(url, json={**item, "version": 3})).status_code == 200
        async with sessions.begin() as db:
            worker = await db.get(Worker, new_id)
            assert worker.phone == "79000000123" and worker.chat_id is None
            worker.phone = "8 (900) 000-01-23"
            worker.chat_id = "77"
        assert (await client.post(url, json={**item, "version": 4})).status_code == 200
        async with sessions.begin() as db:
            worker = await db.get(Worker, new_id)
            assert worker.phone == "8 (900) 000-01-23" and worker.chat_id == "77"
        assert (await client.post(url + "/toggle?active=false&version=5")).status_code == 200
        assert (await client.post(directory + "/1/toggle?active=false")).status_code == 403
        employees = (await client.get(team)).json()
        assert {row["id"] for row in employees} == {1, 3}
        assert all(set(row) == {"name", "id", "roles", "avatar"} for row in employees)
        async with sessions.begin() as db:
            (await db.get(Worker, 1)).is_active = False
        assert (await client.get("me")).status_code == 401
        await client.post("logout")
        assert not client.cookies
        assert (await client.get("me")).status_code == 401
        async with sessions.begin() as db:
            (await db.get(Worker, 1)).is_active = True
            db.add(Worker(id=2, phone=number, chat_id="43"))
        now = web_auth.time.time()
        monkeypatch.setattr(web_auth.time, "time", lambda: now + 61)
        await request_code()
        assert len(sent) == 1
        async with sessions.begin() as db:
            await db.delete(await db.get(Worker, 2))
        challenge = await request_code()
        assert len(sent) == 2
        wrong = "000000" if sent[-1][1] != "000000" else "111111"
        for _ in range(5):
            assert await verify(wrong) == 401
        assert await verify(sent[-1][1]) == 401
        monkeypatch.setattr(web_auth.time, "time", lambda: now + 122)
        challenge = await request_code()
        monkeypatch.setattr(web_auth.time, "time", lambda: now + 423)
        assert await verify(sent[-1][1]) == 401
    await engine.dispose()


async def test_doctor_schedule():
    from app.infrastructure.db.models import Appointment

    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine)() as db:
        doctor = Worker(id=1, full_name="Иван Петров")
        db.add_all(
            [
                doctor,
                Appointment(worker_id=1, branch_id=1, role="doctor"),
                Worker(id=2, full_name="Анна"),
                Shift(
                    id=1,
                    legacy_doctor_id=1,
                    doctor_name=" Иван  ПЕТРОВ ",
                    date=date.today(),
                    type="morning",
                    scheduled_assistant_name="Дарья",
                    assistant_id=2,
                ),
                Shift(
                    id=2,
                    legacy_doctor_id=1,
                    doctor_name="Иван Петров",
                    date=date.today(),
                    type="evening",
                    scheduled_assistant_name="Вера",
                ),
                Shift(id=3, doctor_name="Другой", date=date.today()),
                Shift(id=4, doctor_name="Иван Петров", date=date.today() - timedelta(days=1)),
            ]
        )
        rows = await upcoming(SqlStaffStore(db), doctor, ["doctor"])
        assert [row["team"] for row in rows] == [
            {"planned": "Дарья", "actual": "Анна"},
            {"planned": "Вера", "actual": None},
        ]
        assert not await upcoming(SqlStaffStore(db), doctor, ["assistant"])
        db.add_all([Worker(id=3, full_name="Иван Петров"), Appointment(worker_id=3, branch_id=1, role="doctor")])
        assert len(await upcoming(SqlStaffStore(db), doctor, ["doctor"])) == 2
        assert not await upcoming(SqlStaffStore(db), await db.get(Worker, 3), ["doctor"])
    await engine.dispose()


async def test_personal_assistant_plan():

    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine)() as db:
        worker = Worker(id=1, full_name="Анна Иванова")
        day = date.today() + timedelta(days=1)
        db.add_all(
            [
                worker,
                Worker(id=2, full_name="Вера"),
                Shift(
                    id=1,
                    date=day,
                    legacy_planned_id=1,
                    scheduled_assistant_name=" анна  ИВАНОВА ",
                    cabinet="3",
                    doctor_name="Врач",
                ),
                Shift(id=2, date=day, scheduled_assistant_name="Вера"),
                Shift(id=3, date=day, legacy_planned_id=1, scheduled_assistant_name=worker.full_name, assistant_id=2),
                Shift(id=4, date=day, legacy_planned_id=1, scheduled_assistant_name=worker.full_name, assistant_id=1),
            ]
        )
        for role in ("assistant", "head_nurse"):
            rows = await upcoming(SqlStaffStore(db), worker, [role])
            assert [(r["id"], r["status"]) for r in rows] == [(1, "planned"), (3, "covered"), (4, "signed")]
            assert rows[0]["room"] == "3" and rows[0]["doctor"] == "Врач"
        db.add(Worker(id=3, full_name=worker.full_name))
        worker.full_name = "Новое имя"
        assert [r["id"] for r in await upcoming(SqlStaffStore(db), worker, ["assistant"])] == [1, 3, 4]
        assert not await upcoming(SqlStaffStore(db), await db.get(Worker, 3), ["assistant"])
    await engine.dispose()


async def test_existing_chat_cannot_claim_another_card_or_replace_a_number(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite://")
    sessions = async_sessionmaker(engine)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    monkeypatch.setattr(repositories, "async_session", sessions)
    registration = RegistrationService(repositories.SqlAlchemyWorkerRepository())
    async with sessions.begin() as db:
        db.add_all(
            [
                Worker(id=1, chat_id="41", phone=" "),
                Worker(id=2, chat_id="42", is_active=False),
                Worker(id=3, chat_id="43"),
                Worker(id=4, chat_id="43"),
                Worker(id=5, phone="8 (900) 123-45-67"),
                Worker(id=6, phone="79000000011", is_active=False),
            ]
        )
    assert not await registration.register_phone(41, "+79001234567")
    assert not await registration.register_phone(41, "79000000011")
    assert not await registration.register_phone(42, "79000000022")
    assert not await registration.register_phone(43, "79000000022")
    assert await registration.register_phone(41, "79000000022")
    assert not await registration.register_phone(41, "79000000033")
    async with sessions() as db:
        assert (await db.get(Worker, 1)).phone == "79000000022"
        assert (await db.get(Worker, 5)).chat_id is None
        assert (await db.get(Worker, 2)).phone is None
    await engine.dispose()


async def test_anonymous_request_does_not_open_a_session(monkeypatch):
    def unexpected_session():
        raise AssertionError("an anonymous request must not open a database session")

    monkeypatch.setattr(web_auth, "async_session", unexpected_session)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://clinic.test") as client:
        assert (await client.get("/api/auth/me")).status_code == 401
