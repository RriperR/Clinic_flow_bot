from datetime import date, timedelta
from types import SimpleNamespace

from app.application.reports.actual import actual_reports


def test_actual_shifts():
    today = date(2026, 12, 17)

    def shift(days, planned=None, manual=False, assistant=1):
        return SimpleNamespace(
            date=today - timedelta(days=days), assistant_id=assistant, scheduled_assistant_name=planned, manual=manual
        )

    workers = [(1, "А"), (2, "Б В"), (3, "Г"), (4, "Г")]
    rows = [
        shift(0),
        shift(-1),
        shift(1, "б  в"),
        shift(1, "Г"),
        shift(2, "А", assistant=None),
        shift(7, manual=True),
        shift(8),
        shift(30),
        shift(31),
    ]
    reports = actual_reports(workers, rows, today)
    assert reports[1] == dict(
        shifts_week=3,
        shifts_month=5,
        manual_week=1,
        manual_month=1,
        given_week=0,
        given_month=0,
        replacement_week=1,
        replacement_month=1,
    )
    assert reports[2]["given_week"] == 1
    assert reports[3]["given_month"] == 0
