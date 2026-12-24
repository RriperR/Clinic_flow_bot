from datetime import date, timedelta

from app.domain.shifts.value_objects import no_assistant_required
from app.text_utils import name_key

METRICS = ("shifts", "manual", "given", "replacement")


def period_starts(today: date):
    return {"week": today - timedelta(days=today.weekday()), "month": today.replace(day=1)}


def contributions(workers, shifts, start, end):
    """Use one classification for totals and the underlying shift list."""
    for shift in shifts:
        actual = shift.assistant_id
        if actual not in workers or not shift.date or not start <= shift.date <= end:
            continue
        planned = shift.planned_id
        metrics = ["shifts"]
        if shift.manual:
            metrics.append("manual")
        changed = planned is not None and planned != actual
        if planned is None and not getattr(shift, "plan", None):
            # A spreadsheet lookup error provides no evidence of a replacement.
            label = name_key(shift.scheduled_assistant_name)
            changed = (
                bool(label)
                and not no_assistant_required(label)
                and label != name_key(getattr(shift, "assistant_name", None))
            )
        if changed:
            metrics.append("replacement")
            if planned is not None:
                yield planned, shift, ["given"]
        yield actual, shift, metrics


def actual_reports(workers, shifts, today: date):
    starts = period_starts(today)
    roster = dict(workers)
    reports = {key: {f"{m}_{p}": 0 for p in starts for m in METRICS} for key in roster}
    for key, shift, metrics in contributions(roster, shifts, min(starts.values()), today):
        for period, start in starts.items():
            if shift.date >= start:
                for metric in metrics:
                    reports[key][f"{metric}_{period}"] += 1
    return reports
