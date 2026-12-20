from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, text

from app.application.surveys.flow_use_case import SurveyFlowService
from app.domain.workers.roles import ASSISTANT_POSITIONS, MAIN_BRANCH, Position
from app.infrastructure.db.mappers import to_pair_entity, to_survey_entity
from app.infrastructure.db.models import Answer, Pair, Shift, Survey, Worker, WorkerRole
from app.infrastructure.db.repositories import (
    SqlAlchemyAnswerRepository,
    SqlAlchemyPairRepository,
    SqlAlchemySurveyRepository,
    SqlAlchemyWorkerRepository,
)
from app.staff import access, employee_dependency, schedule_name

router = APIRouter(prefix="/api/feedback")
flow = SurveyFlowService(
    SqlAlchemyWorkerRepository(), SqlAlchemyPairRepository(), SqlAlchemySurveyRepository(), SqlAlchemyAnswerRepository()
)


class Reply(BaseModel):
    survey_id: int
    answers: list[str] = Field(min_length=5, max_length=5)


async def pending(db, worker):
    # Existing imports identify a respondent by name. Never disclose a namesake's assignments.
    owners = [
        w.id for w in await db.scalars(select(Worker)) if schedule_name(w.full_name) == schedule_name(worker.full_name)
    ]
    if not worker.full_name or owners != [worker.id]:
        return []
    rows = await db.execute(
        select(Pair, Survey)
        .join(Survey, Pair.survey == Survey.speciality)
        .where(
            Pair.subject == worker.full_name,
            Pair.date.between(date.today() - timedelta(days=1), date.today()),
            Pair.status.in_(("ready", "in_progress", "web")),
        )
        .order_by(Pair.id)
    )
    return [
        (pair, survey)
        for pair, survey in rows
        if pair.object and all(getattr(survey, f"question{i}") for i in range(1, 6))
    ]


def questions(survey):
    return [
        {"text": getattr(survey, f"question{i}"), "rating": getattr(survey, f"question{i}_type") == "int"}
        for i in range(1, 6)
    ]


@router.get("")
async def assignments(employee=employee_dependency):
    return [
        dict(id=p.id, day=p.date, colleague=p.object, title=p.survey, survey_id=s.id, questions=questions(s))
        for p, s in await pending(*employee)
    ]


class Selection(BaseModel):
    shifts: set[int] = Field(min_length=1, max_length=500)
    for_doctor: int
    for_assistant: int


async def require_manager(db, actor):
    if not (await access(db, actor))["can_view_team"]:
        raise HTTPException(403)


async def candidates(db, now):
    workers = list(await db.scalars(select(Worker)))
    counts = Counter(schedule_name(w.full_name) for w in workers)
    unique = {
        w.id: w.full_name
        for w in workers
        if w.is_active and schedule_name(w.full_name) and counts[schedule_name(w.full_name)] == 1
    }
    roles = defaultdict(set)
    for role in await db.scalars(select(WorkerRole).where(WorkerRole.branch_id == MAIN_BRANCH)):
        roles[role.worker_id].add(role.role)
    doctors = {schedule_name(n): n for i, n in unique.items() if Position.DOCTOR in roles[i]}
    today = now.date()
    yesterday = today - timedelta(days=1)
    known = {
        (p.date, p.subject, p.object) for p in await db.scalars(select(Pair).where(Pair.date.between(yesterday, today)))
    }
    result = []
    skipped = 0
    ends = {"morning": time(14), "evening": time(21)}
    shifts = await db.scalars(
        select(Shift)
        .where(Shift.date.between(yesterday, today), Shift.assistant_id.is_not(None))
        .order_by(Shift.date.desc(), Shift.id)
    )
    for shift in shifts:
        if shift.type not in ends or datetime.combine(shift.date, ends[shift.type]) > now:
            continue
        if shift.plan and shift.plan.doctor_id is None:
            continue
        doctor = (
            unique.get(shift.plan.doctor_id) if shift.plan else doctors.get(schedule_name(shift.doctor_name))
        )
        assistant = unique.get(shift.assistant_id)
        if (
            not doctor
            or not assistant
            or doctor == assistant
            or not roles[shift.assistant_id].intersection(ASSISTANT_POSITIONS)
        ):
            skipped += 1
            continue
        targets = []
        for subject, target, kind in [(assistant, doctor, "doctor"), (doctor, assistant, "assistant")]:
            key = (shift.date, subject, target)
            if key not in known:
                known.add(key)
                targets.append(kind)
        if targets:
            result.append(dict(id=shift.id, day=shift.date, doctor=doctor, assistant=assistant, targets=targets))
    return result, skipped


async def templates(db):
    surveys = list(await db.scalars(select(Survey).order_by(Survey.speciality)))
    counts = Counter(s.speciality for s in surveys)
    return {
        s.id: s for s in surveys if s.speciality and counts[s.speciality] == 1 and all(q["text"] for q in questions(s))
    }


class Template(BaseModel):
    title: str = Field(max_length=100)
    questions: list[str] = Field(min_length=5, max_length=5)
    ratings: list[bool] = Field(min_length=5, max_length=5)


@router.post("/templates")
async def create_template(data: Template, employee=employee_dependency):
    db, actor = employee
    await require_manager(db, actor)
    if not data.title.strip() or any(not q.strip() or len(q) > 500 for q in data.questions):
        raise HTTPException(422)
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(4819022)"))
    title = "PWA · " + data.title.strip()
    existing = list(await db.scalars(select(Survey)))
    if any(schedule_name(s.speciality) == schedule_name(title) for s in existing):
        raise HTTPException(409)
    # The legacy sheet owns nonnegative IDs. Keep local templates immutable.
    survey = Survey(id=min([-9999, *(s.id for s in existing)]) - 1, speciality=title)
    for i, (question, rating) in enumerate(zip(data.questions, data.ratings, strict=True), 1):
        setattr(survey, f"question{i}", question.strip())
        setattr(survey, f"question{i}_type", "int" if rating else "str")
    db.add(survey)
    await db.commit()
    return {"ok": True}


@router.get("/preview")
async def preview(employee=employee_dependency):
    db, actor = employee
    await require_manager(db, actor)
    pairs, skipped = await candidates(db, datetime.now())
    return dict(
        pairs=pairs,
        skipped=skipped,
        templates=[dict(id=s.id, title=s.speciality, questions=questions(s)) for s in (await templates(db)).values()],
    )


@router.post("/assign")
async def assign(data: Selection, employee=employee_dependency):
    db, actor = employee
    await require_manager(db, actor)
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(4819022)"))
    surveys = await templates(db)
    if data.for_doctor not in surveys or data.for_assistant not in surveys:
        raise HTTPException(422)
    pairs, _ = await candidates(db, datetime.now())
    if not data.shifts.issubset({p["id"] for p in pairs}):
        raise HTTPException(409)
    count = 0
    for pair in pairs:
        if pair["id"] not in data.shifts:
            continue
        for kind in pair["targets"]:
            other = "assistant" if kind == "doctor" else "doctor"
            survey = surveys[data.for_doctor if kind == "doctor" else data.for_assistant]
            db.add(
                Pair(
                    subject=pair[other],
                    object=pair[kind],
                    date=pair["day"],
                    survey=survey.speciality,
                    status="web",
                    weekday=pair["day"].strftime("%A"),
                )
            )
            count += 1
    await db.commit()
    return {"count": count}


@router.get("/summary")
async def summary(worker_id: int | None = None, employee=employee_dependency):
    db, actor = employee
    target = actor
    if worker_id is not None and worker_id != actor.id:
        await require_manager(db, actor)
        target = await db.get(Worker, worker_id)
        if not target or not target.is_active:
            raise HTTPException(404)
    name = schedule_name(target.full_name)
    if not name or sum(schedule_name(n) == name for n in await db.scalars(select(Worker.full_name))) != 1:
        raise HTTPException(409)
    surveys = {s.speciality: s for s in (await templates(db)).values()}
    answers = await db.scalars(select(Answer).where(Answer.object == target.full_name))
    return published_summary(answers, surveys, date.today())


def published_summary(answers, surveys, today):
    # Publish only whole cohorts. Totals must never include a suppressed cohort.
    cutoff = (today - timedelta(days=7)).replace(day=1)
    last = (cutoff - timedelta(days=1)).replace(day=1)
    groups = defaultdict(list)
    for answer in answers:
        author = schedule_name(answer.subject)
        submitted = answer.completed_at.date() if answer.completed_at else answer.survey_date
        survey = surveys.get(answer.survey)
        if not author or not survey or not submitted or submitted >= cutoff:
            continue
        batch = submitted.replace(day=1)
        for i, q in enumerate(questions(survey), 1):
            value = (getattr(answer, f"answer{i}") or "").strip()
            question = getattr(answer, f"question{i}") or q["text"]
            if value and (not q["rating"] or value in {"1", "2", "3", "4", "5"}):
                groups[batch, answer.survey, question, q["rating"]].append((author, value))

    ratings = defaultdict(list)
    comments = []
    for (batch, title, question, rating), entries in groups.items():
        if len({author for author, _ in entries}) < 3:
            continue
        age = (last.year - batch.year) * 12 + last.month - batch.month
        if rating:
            ratings[title, question].extend((age, int(value)) for _, value in entries)
        elif batch == last:
            comments.extend(dict(title=title, question=question, value=value) for _, value in entries)

    def average(values, months=None):
        numbers = [n for age, n in values if months is None or age < months]
        return round(sum(numbers) / len(numbers), 2) if numbers else None

    return dict(
        period=last.strftime("%m.%Y"),
        comments=sorted(comments, key=lambda c: (c["question"], c["value"])),
        ratings=[
            dict(title=t, question=q, month=average(v, 1), half=average(v, 6), total=average(v), count=len(v))
            for (t, q), v in sorted(ratings.items())
        ],
    )


@router.post("/{pair_id}")
async def submit(pair_id: int, data: Reply, employee=employee_dependency):
    for pair, survey in await pending(*employee):
        if pair.id != pair_id or data.survey_id != survey.id:
            continue
        answers = [value.strip() for value in data.answers]
        for question, value in zip(questions(survey), answers, strict=True):
            if not value or len(value) > 4000 or (question["rating"] and value not in {"1", "2", "3", "4", "5"}):
                raise HTTPException(422)
        if await flow.save_answers(to_pair_entity(pair), to_survey_entity(survey), answers):
            return {"ok": True}
    raise HTTPException(409)
