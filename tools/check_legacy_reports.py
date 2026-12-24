"""Aggregate-only checks on the two schemas in deploy/rehearse-legacy."""

import asyncio
import sys
from collections import Counter
from datetime import date

from app.application.reports.actual import actual_reports, contributions, METRICS
from app.infrastructure.db.models import async_session
from app.infrastructure.db.reports import report_data
from app.text_utils import name_key
from sqlalchemy import text


def check_links(workers, shifts, answers):
    names = Counter(name_key(w.full_name) for w in workers.values() if name_key(w.full_name))
    assigned = [s for s in shifts if s.assistant_id is not None]
    print("Assigned, vacant:", len(assigned), len(shifts) - len(assigned))
    print("Missing worker ID:", sum(s.assistant_id not in workers for s in assigned))
    print("Assigned without date:", sum(s.date is None for s in assigned))
    print(
        "Stored assistant name differs from current card:",
        sum(
            bool(name_key(s.assistant_name))
            and name_key(s.assistant_name) != name_key(workers[s.assistant_id].full_name)
            for s in assigned
            if s.assistant_id in workers
        ),
    )
    unresolved = Counter(
        name_key(s.scheduled_assistant_name)
        for s in assigned
        if name_key(s.scheduled_assistant_name) and not names[name_key(s.scheduled_assistant_name)]
    )
    print(
        "Distinct unmatched labels, obvious placeholders:",
        len(unresolved),
        sum(n for k, n in unresolved.items() if k in {"n", "-", "—", "нет", "без ассистента", "вакансия", "#n/a"}),
    )
    for marker in ("n", "-", "—", "нет", "без ассистента", "вакансия", "#n/a"):
        if unresolved[marker]:
            print("Vacancy marker:", marker, unresolved[marker])
    for label, values in (
        (
            "Scheduled assistants",
            [s.scheduled_assistant_name for s in assigned if name_key(s.scheduled_assistant_name)],
        ),
        ("Feedback authors", [a.subject for a in answers]),
        ("Feedback subjects", [a.object for a in answers]),
    ):
        counts = Counter(names[name_key(v)] for v in values)
        print(label, "total, unmatched, ambiguous:", len(values), counts[0], len(values) - counts[0] - counts[1])


async def audit(as_of):
    async with async_session() as db:
        workers = {w.id: w for w in await db.execute(text("SELECT * FROM before_pwa.workers"))}
        shifts = list(await db.execute(text("SELECT * FROM before_pwa.shifts")))
        answers = list(await db.execute(text("SELECT subject,object FROM before_pwa.answers")))
        check_links(workers, shifts, answers)
        start = min((s.date for s in shifts if s.date), default=as_of)
        roster, data = await report_data(db, min(start, as_of), as_of)
        rows = list(data)
        expected = Counter(
            (s.id, s.assistant_id, s.date, bool(s.manual))
            for s in shifts
            if s.assistant_id is not None and s.date and s.date <= as_of
        )
        measured = Counter()
        totals = Counter()
        for uid, s, metrics in contributions(roster, rows, start, as_of):
            totals.update(metrics)
            if "shifts" in metrics:
                measured[(s.id, uid, s.date, "manual" in metrics)] += 1
        print(
            "Assigned through",
            as_of,
            "expected, reported, missing, extra:",
            expected.total(),
            measured.total(),
            (expected - measured).total(),
            (measured - expected).total(),
        )
        print("Replacements, given:", totals["replacement"], totals["given"])
        active = [w for w in workers.values() if w.is_active and w.id in roster]
        for include_today in (False, True):
            stats = actual_reports(roster, [s for s in rows if include_today or s.date < as_of], as_of)
            different = set()
            for period in ("week", "month"):
                for m in METRICS:
                    field = f"{m}_{period}"
                    old = sum(getattr(w, field) for w in active)
                    new = sum(stats[w.id][field] for w in active)
                    delta = [w.id for w in active if getattr(w, field) != stats[w.id][field]]
                    different.update(delta)
                    print(
                        "Including today" if include_today else "Excluding today",
                        field,
                        "legacy, PWA, differing staff:",
                        old,
                        new,
                        len(delta),
                    )
            print("Active workers with any discrepancy:", len(different))
            if not include_today:
                mismatch_names = {workers[uid].full_name for uid in different}
                matched = [
                    s
                    for s in rows
                    if s.date < as_of
                    and s.date >= as_of.replace(day=1)
                    and name_key(s.scheduled_assistant_name) in {name_key(n) for n in mismatch_names}
                ]
                print(
                    "Planned on differing profiles: total, exact name, blank actual:",
                    len(matched),
                    sum(s.scheduled_assistant_name in mismatch_names for s in matched),
                    sum(not name_key(s.assistant_name) for s in matched),
                )
        if expected != measured:
            raise SystemExit("Some legacy shift assignments differ from report details. Review before switching.")


if __name__ == "__main__":
    asyncio.run(audit(date.fromisoformat(sys.argv[1])))
