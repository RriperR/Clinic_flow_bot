import pytest
from app.application import errors
from app.application.directory import replace_roles, upcoming
from app.application.shifts.booking import BookingService
from app.domain.shifts.booking import Actor, ConfirmationRequiredError, ConflictError, Selection
from app.infrastructure.db.booking import SqlBookingStore
from app.infrastructure.db.models import Base, Worker
from app.infrastructure.db.positions import roster
from app.infrastructure.db.staff_store import SqlStaffStore
from app.presentation.errors import as_http
from app.presentation.jobs import Job
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


@pytest.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine)() as db:
        db.add_all(Worker(id=i, full_name="Тёзка") for i in range(1, 5))
        await replace_roles(
            SqlStaffStore(db), 1, {"doctor"}, [Job(role="doctor", speciality=s, alias=s) for s in ("А", "Б")]
        )
        for i in (2, 3):
            await replace_roles(SqlStaffStore(db), i, {"assistant"}, [Job(role="assistant", alias=str(i))])
        await db.commit()
        yield db
    await engine.dispose()


async def test_promotion_preserves_schedule_identity(db):
    store = SqlStaffStore(db)
    original = next(a.id for a, _, _ in await roster(db) if a.worker_id == 2)
    for role in ("head_nurse", "assistant"):
        await replace_roles(store, 2, {role})
        await db.commit()
        assert [(a.id, a.role, alias.label) for a, alias, _ in await roster(db) if a.worker_id == 2] == [
            (original, role, "2")
        ]


async def test_positions(db):
    assert len(await roster(db)) == 4
    with pytest.raises(errors.ConflictError) as conflict:
        await replace_roles(SqlStaffStore(db), 4, {"doctor"}, [Job(role="doctor", alias=" а ")])
    assert as_http(conflict.value).status_code == 409
    assert as_http(conflict.value).detail == "Имя в расписании занято"


async def test_invalid_positions(db):
    with pytest.raises(errors.InvalidInputError) as invalid:
        await replace_roles(SqlStaffStore(db), 4, {"doctor"}, [Job(role="assistant")])
    assert as_http(invalid.value).status_code == 422
    assert as_http(invalid.value).detail == "Проверьте должности"


async def test_import_identity(db):
    from dataclasses import replace
    from datetime import date, timedelta

    from app.domain.shifts.value_objects import ShiftImportRow
    from app.infrastructure.db.models import ScheduleIssue, Shift
    from app.infrastructure.db.reports import report_details
    from app.infrastructure.db.repositories import SqlAlchemyShiftRepository
    from sqlalchemy import select

    day = date.today() + timedelta(days=1)
    row = ShiftImportRow("Строка", day, "morning", "Другой", "", "1", "а", "2")
    repo = SqlAlchemyShiftRepository(db)
    assert await repo.sync_schedule([row]) == 1
    await db.commit()
    assert await repo.sync_schedule([row]) == 1
    assert await repo.sync_schedule([row, replace(row, doctor_alias="???")]) == 1
    assert await db.scalar(select(ScheduleIssue))
    shift = (await db.scalars(select(Shift))).one()
    assert shift.plan.doctor.worker_id == 1
    assert await upcoming(SqlStaffStore(db), await db.get(Worker, 2), ["assistant"])
    assert not await upcoming(SqlStaffStore(db), await db.get(Worker, 3), ["assistant"])
    assert (await report_details(db, 1, day, day, doctor=True))[0]["actual"] is None
    shift.assistant_id = 3
    assert (await report_details(db, 1, day, day, doctor=True))[0]["id"] == shift.id
    assert (await report_details(db, 2, day, day))[0]["metrics"] == ["given"]
    assert "replacement" in (await report_details(db, 3, day, day))[0]["metrics"]


def test_sheet_headers():
    from unittest.mock import Mock

    from app.infrastructure.sheets.gateway import SheetsGateway

    gateway = Mock()
    gateway.settings.schedule_table = ""
    sheet = gateway._require_main_sheet.return_value
    sheet.get_all_values.return_value = [[""] * 7 + ["Врач (Имя)", "Ассистент (Имя)"], [""] * 7 + ["А"]]
    assert SheetsGateway.read_shifts(gateway)[0][7:] == ["А", ""]
    sheet.get_all_values.return_value = [[""] * 7, [""] * 7]
    gateway.settings.require_aliases = True
    with pytest.raises(ValueError):
        SheetsGateway.read_shifts(gateway)
    gateway.settings.require_aliases = False
    assert len(SheetsGateway.read_shifts(gateway)[0]) == 7


async def choose(db, worker, data, day, slot):
    service = BookingService()
    service.guess_shift_type_from_now = lambda: (slot, day)
    await service.change(SqlBookingStore(db), Actor(worker.id, worker.full_name, True, True), data)


async def test_manual_positions(db):
    from datetime import date

    from app.infrastructure.db.models import Shift
    from sqlalchemy import select

    day = date.today()
    worker = await db.get(Worker, 2)
    target = (await roster(db))[1][0].id
    data = Selection(day=day, slot="morning", action="create", target=target, position_id=target)
    await choose(db, worker, data, day, "morning")
    data.action = "manual"
    await choose(db, await db.get(Worker, 2), data, day, "morning")
    row = (await db.scalars(select(Shift))).one()
    assert row.plan.doctor_position == target and row.speciality == "Б"
    assert row.assistant_id == 2 and not row.manual
    with pytest.raises(ConfirmationRequiredError):
        await choose(db, await db.get(Worker, 3), data, day, "morning")
    data.extra_confirmed = True
    await choose(db, await db.get(Worker, 3), data, day, "morning")
    assert set(await db.scalars(select(Shift.assistant_id))) == {2, 3}


def test_doctor_choice_labels():
    from app.presentation.booking import choice_labels

    single = (1, "Иванов Иван", "Хирургия", "Иван")
    assert choice_labels([single]) == {1: "Иванов Иван"}
    other = (2, "иванов  Иван", "Терапия", "Иван К.")
    assert choice_labels([single, other])[1] == "Иванов Иван · Хирургия"
    twin = (3, "Иванов Иван", "Хирургия", "Иван М.")
    assert choice_labels([single, twin])[3] == "Иванов Иван · Иван М."
    assert choice_labels([single, (4, *single[1:])])[4] == "Иванов Иван · №4"


async def test_sterilization_plan(db):
    from datetime import date, timedelta

    from app.domain.shifts.value_objects import ShiftImportRow
    from app.infrastructure.db.models import Shift
    from app.infrastructure.db.reports import report_details
    from app.infrastructure.db.repositories import SqlAlchemyShiftRepository
    from sqlalchemy import select

    day = date.today() + timedelta(days=1)
    from app.infrastructure.db.models import Cabinet, SterilizationAlias, SterilizationRoom

    db.add_all(
        [
            Cabinet(id=1, name="Стерилизационная"),
            SterilizationRoom(cabinet_id=1),
            SterilizationAlias(cabinet_id=1, key="ст.1", label="Ст.1"),
        ]
    )
    row = ShiftImportRow("Стерилизационная", day, "morning", "А", "Стерилизация", "Ст.1", "Ст", "2")
    repo = SqlAlchemyShiftRepository(db)
    for _ in range(2):
        assert await repo.sync_schedule([row]) == 1
    shift = (await db.scalars(select(Shift))).one()
    assert shift.plan.doctor_id is None and shift.plan.assistant.worker_id == 2
    assert (await upcoming(SqlStaffStore(db), await db.get(Worker, 2), ["assistant"]))[0]["status"] == "planned"
    assert await repo.add_by_id(3, "Тёзка", shift.id)
    assert (await report_details(db, 2, day, day))[0]["metrics"] == ["given"]
    assert (await report_details(db, 3, day, day))[0]["doctor_id"] is None


async def test_schedule_room_mapping(db):
    from datetime import date, timedelta

    from app.domain.shifts.value_objects import ShiftImportRow
    from app.infrastructure.db.models import Cabinet, ScheduleIssue, Shift, SterilizationAlias, SterilizationRoom
    from app.infrastructure.db.repositories import SqlAlchemyShiftRepository
    from sqlalchemy import select

    db.add_all(
        [
            Cabinet(id=1, name="Стерилизационная"),
            SterilizationRoom(cabinet_id=1),
            SterilizationAlias(key="а", label="А", cabinet_id=1),
            SterilizationAlias(key="б", label="Б", cabinet_id=1),
        ]
    )
    day = date.today() + timedelta(days=1)
    rows = [
        ShiftImportRow("Стерилизационная", day, "morning", "Тёзка", "Стерилизация", label, "Ст", alias)
        for label, alias in [(" А ", "2"), ("Б", "3"), ("неизвестно", "2")]
    ]
    repo = SqlAlchemyShiftRepository(db)
    for _ in range(2):
        assert await repo.sync_schedule(rows) == 2
    assert [(s.cabinet_id, s.planned_id) for s in await db.scalars(select(Shift).order_by(Shift.id))] == [
        (1, 2),
        (1, 3),
    ]
    assert "неизвестно" in (await db.scalar(select(ScheduleIssue))).message


async def test_duplicate_room_name_cannot_route_an_import(db):
    from app.infrastructure.db.models import Cabinet, SterilizationAlias, SterilizationRoom
    from app.infrastructure.db.sterilization import schedule_rooms

    for i, label in enumerate(["Стерилизационная", " стерилизационная "], 1):
        db.add_all([Cabinet(id=i, name=label), SterilizationRoom(cabinet_id=i)])
    db.add(SterilizationAlias(key="а", label="А", cabinet_id=2))
    assert await schedule_rooms(db) == {"а": 2}


async def test_two_branches_and_distinct_chairs_survive_rename(db):
    from datetime import date, timedelta

    from app.domain.shifts.value_objects import ShiftImportRow
    from app.infrastructure.db.models import Branch, Cabinet, CabinetAlias, Shift
    from app.infrastructure.db.repositories import SqlAlchemyShiftRepository
    from sqlalchemy import select

    day = date.today() + timedelta(days=1)
    db.add_all([Branch(id=1, name="А"), Branch(id=2, name="Б")])
    labels = ["2.1", "2.2", "2(Г)"]
    db.add_all([Cabinet(id=1, branch_id=1, name="Кабинет 2"), Cabinet(id=3, branch_id=2, name="Кабинет 2")])
    for i, label in enumerate(labels, 1):
        db.add(CabinetAlias(key=label.casefold(), cabinet_id=3 if i == 3 else 1, chair_no=i if i < 3 else None))
    repo = SqlAlchemyShiftRepository(db)
    rows = [ShiftImportRow("Врач", day, "morning", "План", "", label, "а", "2") for label in labels]
    assert await repo.sync_schedule(rows) == 3
    await db.flush()
    query = select(Shift.id, Shift.cabinet_id, Shift.branch_id, Shift.chair_no, Shift.session_id).order_by(Shift.id)
    before = (await db.execute(query)).all()
    assert [tuple(r[1:4]) for r in before] == [(1, 1, 1), (1, 1, 2), (3, 2, None)]
    assert before[0].session_id is not None and before[0].session_id == before[1].session_id
    (await db.get(Worker, 1)).full_name = "Новое имя"
    await repo.sync_schedule(rows)
    assert (await db.execute(query)).all() == before


async def test_manual_shift_requires_branch_for_doctor(db):
    from datetime import date

    from app.infrastructure.db.models import Branch, Shift
    from sqlalchemy import select

    db.add_all([Branch(id=1, name="А"), Branch(id=2, name="Б")])
    day = date.today()
    position = (await roster(db))[0][0].id
    data = Selection(day=day, slot="morning", action="manual", target=position, position_id=position)
    worker = await db.get(Worker, 2)
    with pytest.raises(ConflictError):
        await choose(db, worker, data, day, "morning")
    data.branch_id = 2
    await choose(db, worker, data, day, "morning")
    assert await db.scalar(select(Shift.branch_id)) == 2
