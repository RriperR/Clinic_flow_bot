from collections import Counter, defaultdict
from datetime import timedelta

from sqlalchemy import select, text

from app.domain.shifts.value_objects import finished_slot
from app.domain.workers.roles import ASSISTANT_POSITIONS, MAIN_BRANCH, Position
from app.infrastructure.db.models import Appointment, Pair, Shift, Survey, Worker


async def lock_assignments(db):
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(4819022)"))


def questions(survey):
    return [
        {"text": getattr(survey, f"question{i}"), "rating": getattr(survey, f"question{i}_type") == "int"}
        for i in range(1, 6)
    ]


def pending_query(worker, today):
    return (
        select(Pair, Survey)
        .join(Survey, (Pair.survey_id == Survey.id) | (Pair.survey_id.is_(None) & (Pair.survey == Survey.speciality)))
        .where(
            Pair.subject_id == worker.id,
            Pair.date.between(today - timedelta(days=1), today),
            Pair.status.in_(("ready", "in_progress", "web")),
            Pair.object_id.is_not(None),
            Pair.object_id.not_in(select(Worker.id).where(Worker.legacy_placeholder)),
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
    result = []
    skipped = 0
    shifts = await db.scalars(
        select(Shift)
        .where(Shift.date.between(yesterday, today), Shift.assistant_id.is_not(None))
        .order_by(Shift.date.desc(), Shift.id)
    )
    for shift in shifts:
        if not finished_slot(shift.date, shift.type, now):
            continue
        doctor = active.get(shift.doctor_id)
        assistant = active.get(shift.assistant_id)
        if (
            not doctor
            or not assistant
            or shift.doctor_id == shift.assistant_id
            or Position.DOCTOR not in roles[shift.doctor_id]
            or not roles[shift.assistant_id].intersection(ASSISTANT_POSITIONS)
        ):
            skipped += 1
            continue
        targets = []
        for subject, target, kind in [
            (shift.assistant_id, shift.doctor_id, "doctor"),
            (shift.doctor_id, shift.assistant_id, "assistant"),
        ]:
            key = (shift.date, subject, target)
            if key not in known:
                known.add(key)
                targets.append(kind)
        if targets:
            result.append(
                dict(
                    id=shift.id,
                    day=shift.date,
                    doctor=doctor,
                    assistant=assistant,
                    doctor_id=shift.doctor_id,
                    assistant_id=shift.assistant_id,
                    targets=targets,
                )
            )
    return result, skipped


async def templates(db):
    surveys = list(await db.scalars(select(Survey).order_by(Survey.speciality)))
    counts = Counter(s.speciality for s in surveys)
    return {
        s.id: s for s in surveys if s.speciality and counts[s.speciality] == 1 and all(q["text"] for q in questions(s))
    }


def create_pairs(db, pairs, surveys):
    count = 0
    for pair in pairs:
        for kind in pair["targets"]:
            other = "assistant" if kind == "doctor" else "doctor"
            survey = surveys[kind]
            db.add(
                Pair(
                    subject_id=pair[other + "_id"],
                    object_id=pair[kind + "_id"],
                    subject=pair[other],
                    object=pair[kind],
                    date=pair["day"],
                    survey=survey.speciality,
                    survey_id=survey.id,
                    status="web",
                    weekday=pair["day"].strftime("%A"),
                )
            )
            count += 1
    return count


DEFAULTS = {
    "doctor": (
        "Работа с врачом",
        "Насколько понятными были просьбы врача?",
        "Как вы оцените взаимодействие во время приёма?",
    ),
    "assistant": (
        "Работа с ассистентом",
        "Как был подготовлен кабинет?",
        "Как вы оцените помощь ассистента на приёме?",
    ),
}


async def auto_assign(db, now, template_ids):
    await lock_assignments(db)
    pairs, skipped = await candidates(db, now)
    if not pairs:
        return 0, skipped
    available = await templates(db)
    chosen = {}
    for kind, (title, first, second) in DEFAULTS.items():
        template_id = template_ids.get(kind)
        if template_id is not None:
            if template_id not in available:
                raise ValueError(f"Unknown feedback template for {kind}: {template_id}")
            chosen[kind] = available[template_id]
            continue
        title = "PWA · " + title + " · авто"
        survey = next((s for s in available.values() if s.speciality == title), None)
        if not survey:
            if await db.scalar(select(Survey.id).where(Survey.speciality == title)) is not None:
                raise ValueError(f"Invalid feedback template for {kind}")
            smallest = await db.scalar(select(Survey.id).order_by(Survey.id).limit(1))
            survey = Survey(
                id=min(-9999, smallest or 0) - 1,
                speciality=title,
                question1=first,
                question1_type="int",
                question2=second,
                question2_type="int",
                question3="Насколько слаженно прошла смена?",
                question3_type="int",
                question4="Что особенно помогло?",
                question4_type="str",
                question5="Что можно улучшить?",
                question5_type="str",
            )
            db.add(survey)
            await db.flush()
        chosen[kind] = survey
    return create_pairs(db, pairs, chosen), skipped
