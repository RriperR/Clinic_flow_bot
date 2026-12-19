from datetime import date, timedelta

METRICS = ("shifts", "manual", "given", "replacement")


def period_starts(today: date):
    return {"week": today - timedelta(days=today.weekday()), "month": today.replace(day=1)}


def normalized(name):
    return " ".join((name or "").casefold().split())


def contributions(workers, shifts, start, end):
    """Use one classification for totals and the underlying shift list."""
    names = {}
    for worker_id, name in workers.items():
        key = normalized(name)
        if key:
            names[key] = worker_id if key not in names else None

    for shift in shifts:
        actual = shift.assistant_id
        if actual not in workers or not shift.date or not start <= shift.date <= end:
            continue
        key = normalized(shift.scheduled_assistant_name)
        plan = getattr(shift, "plan", None)
        planned = (plan.assistant.worker_id if plan.assistant else None) if plan else names.get(key)
        metrics = ["shifts"]
        if shift.manual:
            metrics.append("manual")
        changed = planned is not None and planned != actual
        if not plan:
            changed = key and key not in (
                normalized(workers[actual]),
                normalized(getattr(shift, "assistant_name", None)),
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
