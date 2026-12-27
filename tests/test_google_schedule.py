from unittest.mock import AsyncMock, Mock, patch

import pytest
from app.application.admin.sync_use_case import AdminSyncService, parse_schedule
from app.config import SheetsSettings
from app.infrastructure.sheets.gateway import schedule_rows, SHEETS, SheetsGateway

HEADER = [
    "День недели",
    "Смиена",
    "Дата",
    "Врач (ФИО)",
    "Ассистент (ФИО)",
    "Специальность смены",
    "Кабинет",
    "Врач (Имя)",
    "Ассистент (Имя)",
]
ROW = ["Пн", "1", "20.12.2030", "Врач", "Ассистент", "Терапия", "2", "Док", "Асс"]


def settings(source="source", target="target"):
    return SheetsSettings(GOOGLE_SCHEDULE_SPREADSHEET_ID=source, GOOGLE_BOT_SPREADSHEET_ID=target)


async def test_separate_clients():
    with (
        patch("app.infrastructure.sheets.gateway.Credentials.from_service_account_file") as credentials,
        patch("gspread.authorize") as auth,
    ):
        reader, writer = Mock(), Mock()
        auth.side_effect = [reader, writer]
        gateway = SheetsGateway(settings("https://docs.google.com/spreadsheets/d/source/edit#gid=1"))
        sheet = reader.open_by_key.return_value.worksheet.return_value
        sheet.get.return_value = [
            HEADER,
            ROW,
            ROW[:4] + ["#N/A"] + ROW[5:7] + ["Другой", "N"],
            ["", "1", "20.12.2030", "#N/A"],
        ]
        repo = AsyncMock()
        await AdminSyncService(gateway, Mock(), Mock(), Mock(), repo).sync_shifts()
        a, b = repo.sync_schedule.await_args.args[0]
        assert a.doctor_alias == "Док" and a.assistant_alias == "Асс"
        assert b.assistant_required is False
        assert not b.assistant_alias and not b.scheduled_assistant_name
        reader.open_by_key.assert_called_once_with("source")
        reader.open_by_key.return_value.worksheet.assert_called_once_with("Таблицы")
        sheet.get.assert_called_once_with("A:I")
        writer.open_by_key.assert_not_called()
        assert gateway.spreadsheet
        writer.open_by_key.assert_called_once_with("target")
        assert [x.kwargs["scopes"] for x in credentials.call_args_list] == [[SHEETS + ".readonly"], [SHEETS]]


def test_source_cannot_receive_exports():
    with pytest.raises(ValueError):
        SheetsGateway(settings(target="https://docs.google.com/spreadsheets/d/source/edit"))


def test_no_fallback(monkeypatch):
    client = Mock()
    client.open_by_key.side_effect = PermissionError
    monkeypatch.setattr(SheetsGateway, "_client", lambda *_: client)
    with pytest.raises(PermissionError):
        SheetsGateway(settings()).read_shifts()
    client.open_by_key.assert_called_once_with("source")


@pytest.mark.parametrize(
    "rows", [[], [HEADER], [HEADER[:7], ROW], [HEADER, ROW[:7] + ["", "Асс"]], [HEADER, ROW[:7] + ["#REF!"]]]
)
def test_invalid_source(rows):
    with pytest.raises(ValueError):
        parse_schedule(schedule_rows(rows))


@pytest.mark.parametrize(
    ("source", "target", "jobs"),
    [
        ("", "", {}),
        ("source", "", {"sync_shifts": (6, 0)}),
        ("", "target", {"export_shifts": (4, 0), "export_workers": (5, 55), "sync_shifts": (6, 0)}),
        ("source", "target", {"export_shifts": (4, 0), "export_workers": (5, 55), "sync_shifts": (6, 0)}),
    ],
)
async def test_scheduler(source, target, jobs):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from app.scheduler import create_scheduler

    cfg = settings(source, target)
    scheduler = create_scheduler(cfg, AsyncMock())
    now = datetime(2026, 1, 1, tzinfo=ZoneInfo("Europe/Moscow"))
    assert str(scheduler.timezone) == "Europe/Moscow"
    times = {job.id: job.trigger.get_next_fire_time(None, now) for job in scheduler.get_jobs()}
    first = times.pop("feedback")
    assert first.hour == 14 and scheduler.get_job("feedback").trigger.get_next_fire_time(first, first).hour == 21
    assert {k: (t.hour, t.minute) for k, t in times.items()} == jobs


def test_readonly_check(capsys):
    from app.scheduler import check_schedule

    gateway = Mock()
    gateway.read_shifts.return_value = [ROW]
    check_schedule(gateway)
    output = capsys.readouterr().out
    assert "2030-12-20" in output and "Док" not in output
    assert len(gateway.method_calls) == 1


async def test_partial_day():
    from datetime import date

    bad = ROW.copy()
    bad[4] = "#REF!"
    source, repo = Mock(), AsyncMock()
    source.read_shifts.return_value = schedule_rows([HEADER, bad, ROW, ROW[:7] + ["#REF!", "Асс"]])
    await AdminSyncService(source, Mock(), Mock(), Mock(), repo).sync_shifts()
    call = repo.sync_schedule.await_args
    assert len(call.args[0]) == 1
    assert call.kwargs["protected_dates"] == {date(2030, 12, 20)}


@pytest.mark.parametrize("marker", ["#N/A", " N/A ", "#Н/Д"])
def test_no_assistant_overrides_stale_alias(marker):
    row = ROW.copy()
    row[4] = marker
    skipped = []
    [shift] = parse_schedule(schedule_rows([HEADER, row]), skipped)
    assert not skipped
    assert shift.assistant_required is False
    assert shift.doctor_alias == "Док" and shift.cabinet == "2"
    assert shift.assistant_alias is None and shift.scheduled_assistant_name is None
    assert parse_schedule([row[:7]])[0].scheduled_assistant_name is None
