"""Verify every link against the frozen pre-PWA schema. No personal data in stdout."""

import asyncio
from collections import Counter, defaultdict
from datetime import date

from app.application.reports.actual import contributions
from app.infrastructure.db.models import Answer, async_session, Pair, Shift
from app.text_utils import name_key
from sqlalchemy import select, text


async def verify():
    async with async_session() as db:
        people = dict((await db.execute(text("SELECT id, full_name FROM before_pwa.workers"))).all())
        owners = defaultdict(list)
        for wid, label in people.items():
            if name_key(label):
                owners[name_key(label)].append(wid)

        def resolve(label):
            ids = owners.get(name_key(label), [])
            return ids[0] if len(ids) == 1 and not name_key(label).startswith("#") else None

        services = {wid for wid, name in people.items() if name_key(name) in {"стерилизационная", "-----------"}}
        for model in (Pair, Answer):
            rows = list(await db.scalars(select(model)))
            archived = {
                a.id: (a.subject_id, a.object_id)
                for a in await db.execute(
                    text(
                        "SELECT id,subject_id,object_id FROM clinic_archive.pairs"
                        if model is Pair
                        else "SELECT id,subject_id,object_id FROM clinic_archive.answers"
                    )
                )
            }
            for row in rows:
                actual = (row.subject_id, row.object_id)
                if archived.get(row.id, actual) != (resolve(row.subject), resolve(row.object)):
                    raise ValueError(f"Incorrect participant link in {model.__tablename__} #{row.id}")
                if actual != tuple(None if wid in services else wid for wid in archived.get(row.id, actual)):
                    raise ValueError("Invalid live participant link")
            print(
                model.__tablename__,
                "verified including archive",
                len(rows),
                "with both participants in staff",
                sum(row.subject_id is not None and row.object_id is not None for row in rows),
            )
        shifts = list(await db.scalars(select(Shift)))
        expected = Counter()
        for row in shifts:
            planned, actual = resolve(row.scheduled_assistant_name), row.assistant_id
            doctor = resolve(row.doctor_name)
            if name_key(row.doctor_name) in {"стерилизационная", "-----------"}:
                doctor = None
            if (row.doctor_id, row.planned_id) != (doctor, planned):
                raise ValueError(f"Incorrect shift link #{row.id}")
            if actual is None:
                continue
            if actual not in people or not row.date:
                raise ValueError(f"Invalid actual assignment #{row.id}")
            expected[row.id, actual, "shifts"] += 1
            if row.manual:
                expected[row.id, actual, "manual"] += 1
            key = name_key(row.scheduled_assistant_name)
            if key in {"#n/a", "#н/д"}:
                continue
            if key and key not in (name_key(people[actual]), name_key(row.assistant_name)):
                expected[row.id, actual, "replacement"] += 1
                if planned is not None:
                    expected[row.id, planned, "given"] += 1

        def metrics(roster):
            return Counter(
                (shift.id, wid, metric)
                for wid, shift, labels in contributions(roster, shifts, date.min, date.max)
                for metric in labels
            )

        if expected != metrics(people) or expected != metrics(dict.fromkeys(people, "Тёзка")):
            raise ValueError("Per-worker shift metrics differ before/after migration or simulated rename")
        print("Verified shift metrics including simulated rename:", Counter(k[2] for k in expected))
        print(
            "Doctor, planned, actual links:",
            sum(s.doctor_id is not None for s in shifts),
            sum(s.planned_id is not None for s in shifts),
            sum(s.assistant_id is not None for s in shifts),
        )


asyncio.run(verify())
