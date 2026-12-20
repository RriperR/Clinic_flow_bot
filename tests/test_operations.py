import time
from unittest.mock import AsyncMock

import httpx
import pytest
from app import operations, web_auth
from app.infrastructure.db.models import Base, LoginCode, LoginLimit, WebSession
from app.web import app
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


@pytest.fixture
async def sessions(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite://")
    factory = async_sessionmaker(engine)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    monkeypatch.setattr(operations, "async_session", factory)
    monkeypatch.setattr(web_auth, "async_session", factory)
    yield factory
    await engine.dispose()


async def test_health(sessions, monkeypatch):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://test/api/") as c:
        assert (await c.get("ready")).status_code == 200
        assert (await c.get("health")).status_code == 503
        await operations.heartbeat()
        assert (await c.get("health")).status_code == 200
        with pytest.raises(RuntimeError):
            await operations.monitored("feedback", AsyncMock(side_effect=RuntimeError))
        assert (await c.get("health")).json()["failed"] == ["feedback"]
        await operations.monitored("feedback", AsyncMock())
        assert (await c.get("health")).status_code == 200
        now = time.time()
        monkeypatch.setattr(time, "time", lambda: now + 121)
        assert (await c.get("health")).status_code == 503

        def unavailable():
            raise OSError

        monkeypatch.setattr(operations, "async_session", unavailable)
        assert (await c.get("ready")).status_code == 503


async def test_login_limits(sessions, monkeypatch):
    monkeypatch.setattr(web_auth, "TOKEN", "fake")
    monkeypatch.setattr(time, "time", lambda: 1801)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://test/api/auth/", headers={"X-Clinic-Flow": "1"}
    ) as c:
        for i in range(21):
            response = await c.post(
                "request", json={"phone": "79000000000"}, headers={"X-Forwarded-For": f"192.0.2.{i}"}
            )
            assert response.status_code == (200 if i < 20 else 429)
        assert response.headers["retry-after"] == "59"
        assert (await c.post("verify", json={"challenge": "a" * 32, "code": "111111"})).status_code == 401
        monkeypatch.setattr(time, "time", lambda: 1860)
        assert (await c.post("request", json={"phone": "79000000000"})).status_code == 200


async def test_cleanup(sessions):
    now = int(time.time())
    async with sessions.begin() as db:
        db.add_all(
            [
                WebSession(digest="old", identity_id=1, expires=now - 1),
                WebSession(digest="valid", identity_id=1, expires=now + 1000),
                LoginCode(worker_id=1, challenge="old", digest="old", issued=now - 301, attempts=4),
                LoginLimit(bucket="old", window=0, requests=1),
            ]
        )
    await operations.purge_expired()
    async with sessions() as db:
        assert list(await db.scalars(select(WebSession.digest))) == ["valid"]
        assert await db.get(LoginCode, 1) is None
        assert await db.get(LoginLimit, "old") is None
