from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, Mock

import pytest
from app.application.admin.sync_use_case import AdminSyncService
from app.domain.shifts.value_objects import finished_slot, future_slot, ShiftImportRow
from app.infrastructure.db.models import Base, Shift
from app.infrastructure.db.repositories import SqlAlchemyShiftRepository
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


def test_only_before_start():
    day = date(2026, 12, 18)
    assert future_slot(day, "morning", datetime(2026, 12, 18, 7, 29))
    assert not future_slot(day, "morning", datetime(2026, 12, 18, 7, 30))
    assert future_slot(day, "evening", datetime(2026, 12, 18, 13, 59))
    assert not future_slot(day, "evening", datetime(2026, 12, 18, 14))


def test_only_finished_slots_generate_reviews():
    day = date(2026, 12, 18)
    assert not finished_slot(day, "morning", datetime(2026, 12, 18, 13, 59, 59))
    assert finished_slot(day, "morning", datetime(2026, 12, 18, 14))
    assert not finished_slot(day, "evening", datetime(2026, 12, 18, 20, 59, 59))
    assert finished_slot(day, "evening", datetime(2026, 12, 18, 21))
    assert not finished_slot(day, "unknown", datetime(2026, 12, 19))


@pytest.mark.parametrize("bad", [[], [["", "1", "ошибка", "Врач"]], [["", "1", "01.01.2030", "#REF!"]]])
async def test_bad_sheet_does_not_replace_schedule(bad):
    source, repo = Mock(), AsyncMock()
    source.read_shifts.return_value = bad
    service = AdminSyncService(source, Mock(), Mock(), Mock(), repo)
    with pytest.raises(ValueError):
        await service.sync_shifts()
    repo.sync_schedule.assert_not_awaited()


async def test_sync_schedule(monkeypatch):
    from app.infrastructure.db import repositories

    class Morning(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 18, 6)

    monkeypatch.setattr(repositories, "datetime", Morning)
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    day = Morning.now().date()
    async with async_sessionmaker(engine)() as db:
        repo = SqlAlchemyShiftRepository(db)
        db.add_all([
            Shift(id=5, date=day + timedelta(days=1), type="morning", doctor_name="Завтра", from_schedule=True),
            Shift(id=1, date=day, type="morning", doctor_name="Админ"),
            Shift(id=2, date=day, type="morning", doctor_name="Ручная", manual=True),
            Shift(id=3, date=day, type="morning", doctor_name="Занято", from_schedule=True, assistant_id=99),
            Shift(id=4, date=day - timedelta(days=2), type="morning", doctor_name="Вчера", from_schedule=True),
        ])
        first = ShiftImportRow("А", day, "morning", "Анна", "", "1")
        other = ShiftImportRow("Б", day, "evening", "Мария", "", "2")
        changed = ShiftImportRow("В", day, "morning", "Елена", "", "3")
        assert await repo.sync_schedule([first, other, other]) == 2
        await repo.sync_schedule([changed])
        await repo.sync_schedule([changed])
        result = (await db.scalars(select(Shift).order_by(Shift.id))).all()
        assert [s.doctor_name for s in result] == ["Админ", "Ручная", "Занято", "Вчера", "Завтра", "В"]
        assert result[-1].cabinet == "3" and result[-1].scheduled_assistant_name == "Елена"
        past = ShiftImportRow("Вчера", day - timedelta(days=2), "morning")
        assert await repo.sync_schedule([past]) == 0
        tomorrow = ShiftImportRow("Г", day + timedelta(days=1), "evening", "Елена", "", "4")
        assert await repo.sync_schedule([past, changed, tomorrow]) == 2
        assert await repo.sync_schedule([changed]) == 1
        future = (await db.scalars(select(Shift).where(Shift.date > day))).one()
        assert future.doctor_name == "Г" and future.scheduled_assistant_name == "Елена"
        await repo.sync_schedule([first] * 30, truncated=True)
        assert len((await db.scalars(select(Shift))).all()) == 7
    await engine.dispose()


async def test_incomplete_date_preserves_previous_slots():
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    day = datetime.now().date() + timedelta(days=1)
    async with async_sessionmaker(engine)() as db:
        repo = SqlAlchemyShiftRepository(db)
        first = ShiftImportRow("А", day, "morning", None, "", "1")
        other = ShiftImportRow("Б", day, "evening", None, "", "2")
        await repo.sync_schedule([first])
        await repo.sync_schedule([other], protected_dates={day})
        assert set(await db.scalars(select(Shift.doctor_name))) == {"А", "Б"}
        await repo.sync_schedule([other])
        assert list(await db.scalars(select(Shift.doctor_name))) == ["Б"]
    await engine.dispose()


async def test_missing_date_requires_explicit_vacancy_and_never_removes_bookings():
    from app.infrastructure.db.models import ScheduleIssue

    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    day = datetime.now().date() + timedelta(days=2)
    async with async_sessionmaker(engine)() as db:
        repo = SqlAlchemyShiftRepository(db)
        first = ShiftImportRow("А", day, "morning", cabinet="1", assistant_required=False)
        booked = ShiftImportRow("Б", day, "morning", cabinet="2")
        other = ShiftImportRow("В", day + timedelta(days=1), "evening", cabinet="3")
        await repo.sync_schedule([first, booked])
        assert (await db.scalar(select(Shift).where(Shift.cabinet == "1"))).assistant_required is False
        (await db.scalar(select(Shift).where(Shift.cabinet == "2"))).assistant_id = 5
        await repo.sync_schedule([other])
        assert await db.scalar(select(ScheduleIssue).where(ScheduleIssue.day == day))
        assert set(await db.scalars(select(Shift.cabinet))) == {"1", "2", "3"}
        vacancies = {(day, "morning", cabinet) for cabinet in ("1", "2")}
        await repo.sync_schedule([other], empty_chairs=vacancies, protected_dates={day})
        assert set(await db.scalars(select(Shift.cabinet))) == {"1", "2", "3"}
        await repo.sync_schedule([other], empty_chairs=vacancies)
        assert set(await db.scalars(select(Shift.cabinet))) == {"2", "3"}
    await engine.dispose()
