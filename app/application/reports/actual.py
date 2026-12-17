from datetime import date, timedelta

PERIODS = {"week": 7, "month": 30}


def actual_reports(workers, shifts, today: date):
    """Match planned names only when the roster has one unambiguous owner."""
    reports = {}
    names = {}
    for worker_id, name in workers:
        reports[worker_id] = {
            f"{metric}_{period}": 0
            for period in PERIODS
            for metric in ("shifts", "manual", "given", "replacement")
        }
        key = " ".join((name or "").casefold().split())
        if key:
            names[key] = worker_id if key not in names else None

    for shift in shifts:
        actual = shift.assistant_id
        if actual not in reports or not shift.date or shift.date >= today:
            continue
        planned = names.get(" ".join((shift.scheduled_assistant_name or "").casefold().split()))
        for period, days in PERIODS.items():
            if shift.date < today - timedelta(days=days):
                continue
            reports[actual][f"shifts_{period}"] += 1
            if shift.manual:
                reports[actual][f"manual_{period}"] += 1
            if planned is not None and planned != actual:
                reports[actual][f"replacement_{period}"] += 1
                reports[planned][f"given_{period}"] += 1
    return reports
