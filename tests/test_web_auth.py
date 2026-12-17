import asyncio
from datetime import date, timedelta

import httpx
from app import web_auth
from app.infrastructure.db import repositories
from app.infrastructure.db.models import Account, Base, Shift, Worker
from app.web import app
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


def test_web_login(monkeypatch):
    asyncio.run(login_scenario(monkeypatch))


async def login_scenario(monkeypatch):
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
        db.add(Worker(id=1, full_name="Тест", phone="8 (900) 123-45-67", chat_id="42"))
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
