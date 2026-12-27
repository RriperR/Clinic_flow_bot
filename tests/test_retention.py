from datetime import datetime, timedelta, UTC
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from app import admin_alerts, attachments, backup_rotation, retention
from app.application.retention import MOSCOW, year_ago
from app.infrastructure.db.models import (
    AdminUser,
    AuditEvent,
    Base,
    ExpiredMoveFile,
    InstrumentMove,
    MovePhotos,
    Worker,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


@pytest.fixture
async def sessions(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite://")
    factory = async_sessionmaker(engine)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    for module in (retention, admin_alerts):
        monkeypatch.setattr(module, "async_session", factory)
    yield factory
    await engine.dispose()


async def test_retention_retries_and_preserves_history(sessions, monkeypatch, tmp_path):
    store = attachments.LocalStorage(tmp_path)
    monkeypatch.setattr(attachments, "storage", store)
    now = datetime(2028, 2, 29, 8, tzinfo=UTC)
    cutoff = datetime(2027, 2, 28, 8, tzinfo=UTC)
    assert year_ago(now) == cutoff
    old = cutoff - timedelta(seconds=1)
    avatar = "f" * 32
    async with sessions.begin() as db:
        db.add(Worker(id=1, is_active=False, avatar_key=avatar))
        for i, dt in enumerate((old, cutoff, None), 1):
            db.add(InstrumentMove(id=i, moved_at=dt.astimezone(MOSCOW).replace(tzinfo=None) if dt else None))
            db.add(MovePhotos(move_id=i, worker_id=1, before_key=str(i) * 32, after_key=str(i + 4) * 32))
            if dt:
                db.add(AuditEvent(id=i, created=dt, action="staff.update", source="web", details={}))
    for key in ["1", "2", "3", "5", "6", "7", "f"]:
        (tmp_path / (key * 32)).write_bytes(b"file")
    await retention.expire(now)
    original = store.delete

    async def flaky(key):
        if key == "5" * 32:
            raise OSError
        await original(key)

    monkeypatch.setattr(store, "delete", flaky)
    with pytest.raises(RuntimeError):
        await retention.drain()
    async with sessions() as db:
        assert (await db.get(InstrumentMove, 1)).worker_id == 1
        assert list(await db.scalars(select(AuditEvent.id))) == [2]
        assert set(await db.scalars(select(MovePhotos.move_id))) == {2, 3}
        assert list(await db.scalars(select(ExpiredMoveFile.key))) == ["5" * 32]
        assert (await db.get(Worker, 1)).avatar_key == avatar
    monkeypatch.setattr(store, "delete", original)
    await retention.drain()
    assert {path.name for path in tmp_path.iterdir()} == {k * 32 for k in "2367f"}


def test_complete_scheduled_backup_pairs_only(tmp_path):
    names = [(datetime(2026, 1, 1) + timedelta(days=i)).strftime("%Y%m%dT020000Z-") + "a" * 12 for i in range(120)]
    snapshots = []
    for i, name in enumerate(names):
        for j, tags in enumerate((["db", "complete"], ["media"])):
            snapshots.append(dict(hostname="clinic", id=f"{i * 2 + j:064x}", tags=[name, "scheduled", *tags]))
    names_to_keep = set(names) - set(backup_rotation.expired(names))
    assert set(names[-7:]) <= names_to_keep
    assert {n[:6] for n in names_to_keep} == {"202602", "202603", "202604"}
    assert len({datetime.strptime(n[:8], "%Y%m%d").isocalendar()[:2] for n in names_to_keep}) >= 4
    snapshots[0]["tags"].remove("complete")
    snapshots[2]["tags"].remove("scheduled")
    snapshots[3]["tags"].remove("scheduled")
    ids = set(backup_rotation.restic_ids(snapshots))
    assert not ids.intersection(row["id"] for row in snapshots[:4])
    assert ids == {row["id"] for row in snapshots[4:] if row["tags"][0] not in names_to_keep}
    for name in names:
        folder = tmp_path / name[:-4]
        folder.mkdir()
        for filename in backup_rotation.FILES:
            (folder / filename).touch()
    (tmp_path / names[0][:-4] / ".scheduled").unlink()
    backup_rotation.local(tmp_path)
    assert {p.name for p in tmp_path.iterdir()} == {n[:-4] for n in names_to_keep | {names[0]}}


async def test_admin_only_alerts(sessions, tmp_path):
    settings = SimpleNamespace(admin_chat_ids=["10"], token="fake")  # noqa: S106
    async with sessions.begin() as db:
        db.add_all([Worker(id=i, chat_id=str(i + 10), is_active=i != 3) for i in range(1, 5)])
        db.add_all([AdminUser(worker_id=1, chat_id="99"), AdminUser(worker_id=3), AdminUser(chat_id="12")])
    chats = await admin_alerts.recipients(settings)
    assert chats == {"10", "11", "12"}
    (tmp_path / "monitor.started").touch()
    (tmp_path / "backup.failed").touch()
    client = AsyncMock()
    client.get.return_value = httpx.Response(503, json=dict(database="ok", scheduler="ok", failed=["sync_shifts"]))
    client.post.return_value = httpx.Response(200, json={"ok": True})
    issues = await admin_alerts.problems(client, tmp_path)
    assert issues == {"backup", "sync_shifts"}
    for _ in range(2):
        await admin_alerts.notify(client, settings, tmp_path, issues, chats)
    assert client.post.await_count == 3
    assert {c.kwargs["json"]["chat_id"] for c in client.post.await_args_list} == chats
    client.get.side_effect = httpx.ConnectError("unavailable")
    assert "web" in await admin_alerts.problems(client, tmp_path)
    await admin_alerts.notify(client, settings, tmp_path, set(), chats)
    assert client.post.await_count == 6


def test_host_snapshot_is_fresh_and_allowlisted(tmp_path):
    from app.diagnostics import snapshot

    path = tmp_path / "node.json"
    path.write_text('{"updated":10,"disk":92,"other":"hidden"}')
    assert snapshot(path, ("disk",), 11) == {"disk": 92}
    assert snapshot(path, ("disk",), 1000) is None
    assert snapshot(path, ("disk",), 5) is None
    path.write_text("invalid")
    assert snapshot(path, ("disk",), 11) is None


def test_resource_and_deploy_alerts(tmp_path, monkeypatch):
    monkeypatch.setattr(admin_alerts.time, "time", lambda: 1000)
    public = tmp_path / "public"
    public.mkdir()
    assert admin_alerts.host_issues(tmp_path) == {"metrics"}
    node = public / "node.json"
    node.write_text('{"updated":999,"bot":false,"disk":85,"ram":94}')
    (tmp_path / "release.failed").touch()
    assert admin_alerts.host_issues(tmp_path) == {"release", "bot", "disk"}
    node.write_text('{"updated":999,"bot":true,"disk":50,"ram":97}')
    assert admin_alerts.host_issues(tmp_path) == {"release", "ram"}
