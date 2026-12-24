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
        for i in range(101):
            response = await c.post(
                "request", json={"phone": "79000000000"}, headers={"X-Forwarded-For": f"192.0.2.{i}"}
            )
            assert response.status_code == (200 if i < 100 else 429)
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


def test_production_validation(monkeypatch, tmp_path):
    from app.config import load_settings
    from app.preflight import validate

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("LOCAL_DEMO", "0")
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "172.25.0.1")
    for key in ("FEEDBACK_FOR_DOCTOR_ID", "FEEDBACK_FOR_ASSISTANT_ID"):
        monkeypatch.delenv(key, raising=False)
    cfg = load_settings()
    cfg.bot.token = "123:" + ("x" * 35)
    cfg.bot.admin_chat_ids_raw = "42"
    cfg.db.user = cfg.db.name = "clinic"
    cfg.db.password = "password@123:ABC%"  # noqa: S105
    cfg.llm.api_key = cfg.llm.model = cfg.llm.base_url = ""
    cfg.sheets.main_table = cfg.sheets.schedule_table = ""
    assert not validate(cfg)
    monkeypatch.setenv("LOCAL_DEMO", "1")
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "*")
    cfg.sheets.main_table = cfg.sheets.schedule_table = "a" * 45
    cfg.sheets.credentials_path = tmp_path / "absent.json"
    cfg.bot.token = "incomplete"  # noqa: S105
    cfg.llm.api_key = "private"
    errors = validate(cfg)
    assert len(errors) == 6
    assert "private" not in repr(errors) and "incomplete" not in repr(errors)


async def test_survey_log_does_not_send_ratings(monkeypatch):
    from unittest.mock import Mock

    from aiogram.types import CallbackQuery, User
    from app import logging_middleware
    from app.logging_middleware import UserActionLoggingMiddleware

    logger = Mock()
    monkeypatch.setattr(logging_middleware, "actions_logger", logger)
    middleware = UserActionLoggingMiddleware(AsyncMock())
    handler = AsyncMock()
    callback = CallbackQuery(
        id="1", from_user=User(id=4, is_bot=False, first_name="A"), chat_instance="1", data="rate:2:5:123456"
    )
    await middleware(handler, callback, {})
    handler.assert_awaited_once()
    assert not logger.mock_calls


def test_remote_bot_rejects_public_db(monkeypatch):
    from app.config import load_settings
    from app.preflight import validate

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("BOT_TOKEN", "123:" + "x" * 35)
    monkeypatch.setenv("MEDIA_BACKEND", "s3")
    settings = load_settings()
    settings.db.user = settings.db.name = settings.db.password = "fake"  # noqa: S105
    settings.db.host = "10.77.0.1"
    assert not validate(settings, remote_bot=True)
    for host in ("0.0.0.0", "127.0.0.1", "8.8.8.8", "invalid"):  # noqa: S104
        settings.db.host = host
        assert validate(settings, remote_bot=True) == ["BOT_DB_HOST"]
