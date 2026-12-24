from datetime import date, timedelta
from types import SimpleNamespace

from app.application.reports.actual import actual_reports, contributions


def test_missing_plan_lookup_counts_only_attendance():
    day = date(2026, 12, 17)
    workers = {1: "Ассистент"}
    for label in ("#N/A", " #н/д ", "N/A", None):
        row = SimpleNamespace(planned_id=None, scheduled_assistant_name=label, date=day, assistant_id=1, manual=False)
        assert list(contributions(workers, [row], day, day)) == [(1, row, ["shifts"])]
        totals = actual_reports(workers, [row], day)[1]
        assert totals["shifts_week"] == totals["shifts_month"] == 1
        assert totals["replacement_week"] == totals["replacement_month"] == 0
        assert totals["given_week"] == totals["given_month"] == 0
        row.manual = True
        assert list(contributions(workers, [row], day, day)) == [(1, row, ["shifts", "manual"])]


def test_actual_shifts():
    today = date(2026, 12, 17)

    def shift(days, planned=None, manual=False, assistant=1, planned_id=None):
        return SimpleNamespace(
            planned_id=planned_id,
            date=today - timedelta(days=days),
            assistant_id=assistant,
            scheduled_assistant_name=planned,
            manual=manual,
        )

    workers = [(1, "А"), (2, "Б В"), (3, "Г"), (4, "Г")]
    rows = [
        shift(0),
        shift(-1),
        shift(1, "б  в", planned_id=2),
        shift(1, "Г"),
        shift(2, "А", assistant=None),
        shift(3, manual=True),
        shift(8),
        shift(30),
        shift(31),
    ]
    reports = actual_reports(workers, rows, today)
    assert reports[1] == dict(
        shifts_week=4,
        shifts_month=5,
        manual_week=1,
        manual_month=1,
        given_week=0,
        given_month=0,
        replacement_week=2,
        replacement_month=2,
    )
    assert reports[2]["given_week"] == 1
    assert reports[3]["given_month"] == 0


def test_new_month_midweek_and_cancelled_assignment():
    today = date(2026, 1, 1)
    row = SimpleNamespace(
        planned_id=None, date=date(2025, 12, 31), assistant_id=1, manual=False, scheduled_assistant_name=None
    )
    workers = [(1, "А")]
    stats = actual_reports(workers, [row], today)[1]
    assert stats["shifts_week"] == 1 and stats["shifts_month"] == 0
    row.date = today
    assert actual_reports(workers, [row], today)[1]["shifts_month"] == 1
    row.assistant_id = None
    assert not any(actual_reports(workers, [row], today)[1].values())
