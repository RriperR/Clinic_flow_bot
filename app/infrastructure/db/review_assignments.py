from collections import defaultdict
from datetime import timedelta

from sqlalchemy import select, text

from app.domain.surveys.feedback import eligible_pairs, pair_values, valid_templates
from app.domain.workers.roles import MAIN_BRANCH
from app.infrastructure.db.models import Appointment, Pair, Shift, Survey, Worker


async def lock_assignments(db):
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(4819022)"))


def pending_query(worker, today):
    return (
        select(Pair, Survey)
        .join(Survey, (Pair.survey_id == Survey.id) | (Pair.survey_id.is_(None) & (Pair.survey == Survey.speciality)))
        .where(
            Pair.subject_id == worker.id,
            Pair.date.between(today - timedelta(days=1), today),
            Pair.status.in_(("ready", "in_progress", "web")),
            Pair.object_id.is_not(None),
            *(getattr(Survey, f"question{i}") != "" for i in range(1, 6)),
        )
    )


async def candidates(db, now):
    workers = list(await db.scalars(select(Worker)))
    active = {w.id: w.full_name for w in workers if w.active_employee and w.full_name}
    roles = defaultdict(set)
    for role in await db.scalars(select(Appointment).where(Appointment.branch_id == MAIN_BRANCH, Appointment.active)):
        roles[role.worker_id].add(role.role)
    today = now.date()
    yesterday = today - timedelta(days=1)
    known = {
        (p.date, p.subject_id, p.object_id)
        for p in await db.scalars(select(Pair).where(Pair.date.between(yesterday, today)))
    }
    shifts = await db.scalars(
        select(Shift)
        .where(Shift.date.between(yesterday, today), Shift.assistant_id.is_not(None))
        .order_by(Shift.date.desc(), Shift.id)
    )
    return eligible_pairs(shifts, active, roles, known, now)


async def templates(db):
    surveys = list(await db.scalars(select(Survey).order_by(Survey.speciality)))
    return valid_templates(surveys)


def create_pairs(db, pairs, surveys):
    records = [Pair(**values) for values in pair_values(pairs, surveys)]
    db.add_all(records)
    return len(records)
