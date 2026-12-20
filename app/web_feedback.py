from collections import defaultdict
from datetime import date, datetime, timedelta

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.application.surveys.flow_use_case import SurveyFlowService
from app.infrastructure.db.mappers import to_pair_entity, to_survey_entity
from app.infrastructure.db.models import Answer, Pair, Survey, Worker
from app.infrastructure.db.repositories import (
    SqlAlchemyAnswerRepository,
    SqlAlchemyPairRepository,
    SqlAlchemySurveyRepository,
    SqlAlchemyWorkerRepository,
)
from app.infrastructure.db.review_assignments import candidates, create_pairs, lock_assignments, questions, templates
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


@router.get("/count")
async def pending_count(employee=employee_dependency):
    return {"count": len(await pending(*employee))}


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
    await lock_assignments(db)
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
    await lock_assignments(db)
    surveys = await templates(db)
    if data.for_doctor not in surveys or data.for_assistant not in surveys:
        raise HTTPException(422)
    pairs, _ = await candidates(db, datetime.now())
    if not data.shifts.issubset({p["id"] for p in pairs}):
        raise HTTPException(409)
    count = create_pairs(
        db,
        [p for p in pairs if p["id"] in data.shifts],
        {"doctor": surveys[data.for_doctor], "assistant": surveys[data.for_assistant]},
    )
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


class JournalFilter(BaseModel):
    author: str = Field("", max_length=255)
    recipient: str = Field("", max_length=255)
    before: int | None = None


@router.post("/journal")
async def journal(filters: JournalFilter, employee=employee_dependency):
    db, actor = employee
    if not (await access(db, actor))["can_manage_roles"]:
        raise HTTPException(403)
    query = select(Answer)
    if filters.before is not None:
        query = query.where(Answer.id < filters.before)
    for column, term in [(Answer.subject, filters.author), (Answer.object, filters.recipient)]:
        if term.strip():
            query = query.where(column.icontains(term.strip(), autoescape=True))
    rows = list(await db.scalars(query.order_by(Answer.id.desc()).limit(21)))
    return dict(
        more=len(rows) > 20,
        items=[
            dict(
                id=row.id,
                author=row.subject,
                recipient=row.object,
                title=row.survey,
                day=row.survey_date,
                submitted=row.completed_at,
                responses=[
                    dict(question=getattr(row, f"question{i}"), value=getattr(row, f"answer{i}")) for i in range(1, 6)
                ],
            )
            for row in rows[:20]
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
