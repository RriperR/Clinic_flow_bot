from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StrictInt, StringConstraints
from sqlalchemy import select

from app.infrastructure.db.models import Attempt, Quiz, Worker
from app.staff import access, employee_dependency

router = APIRouter(prefix="/api/quizzes")
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]


class Question(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    options: list[Label] = Field(min_length=2, max_length=8)
    correct: StrictInt


class Recipients(BaseModel):
    workers: set[StrictInt] = Field(min_length=1, max_length=500)


class Launch(Recipients):
    title: Label
    questions: list[Question] = Field(min_length=1, max_length=50)


class Submission(BaseModel):
    answers: list[StrictInt | None] = Field(max_length=50)
    finish: bool = Field(strict=True)
    version: StrictInt


async def require_manager(db, actor):
    if not (await access(db, actor))["can_view_team"]:
        raise HTTPException(403)


@router.post("")
async def launch(data: Launch, employee=employee_dependency):
    db, actor = employee
    await require_manager(db, actor)
    for q in data.questions:
        if not 0 <= q.correct < len(q.options) or len(set(q.options)) != len(q.options):
            raise HTTPException(422)
    quiz = Quiz(title=data.title, questions=[q.model_dump() for q in data.questions], creator_id=actor.id)
    db.add(quiz)
    await db.flush()
    return await assign(db, quiz, data.workers)


async def assign(db, quiz, workers):
    active = await db.scalars(select(Worker.id).where(Worker.is_active.is_(True), Worker.id.in_(workers)))
    if set(active) != workers:
        raise HTTPException(422)
    for worker_id in workers:
        db.add(Attempt(quiz_id=quiz.id, worker_id=worker_id, answers=[None] * len(quiz.questions)))
    await db.commit()
    return {"ok": True}


@router.post("/{quiz_id}/assign")
async def extend(quiz_id: int, data: Recipients, employee=employee_dependency):
    db, actor = employee
    await require_manager(db, actor)
    quiz = await db.get(Quiz, quiz_id, with_for_update=True)
    if not quiz:
        raise HTTPException(404)
    existing = await db.scalar(
        select(Attempt.id).where(Attempt.quiz_id == quiz_id, Attempt.worker_id.in_(data.workers)).limit(1)
    )
    if existing is not None:
        raise HTTPException(409)
    return await assign(db, quiz, data.workers)


@router.get("")
async def assigned(employee=employee_dependency):
    db, actor = employee
    rows = await db.execute(
        select(Attempt, Quiz).join(Quiz).where(Attempt.worker_id == actor.id).order_by(Attempt.id.desc())
    )
    return [
        dict(
            id=a.id,
            title=q.title,
            version=a.version,
            answers=a.answers,
            done=a.score is not None,
            questions=[dict(text=item["text"], options=item["options"]) for item in q.questions],
        )
        for a, q in rows
    ]


@router.get("/results")
async def results(employee=employee_dependency):
    db, actor = employee
    await require_manager(db, actor)
    rows = await db.execute(
        select(Attempt, Quiz, Worker.full_name)
        .select_from(Attempt)
        .join(Quiz)
        .join(Worker, Attempt.worker_id == Worker.id)
        .order_by(Attempt.id.desc())
    )
    return [
        dict(id=a.id, worker=a.worker_id, title=q.title, quiz=q.id, name=name, score=a.score, total=len(q.questions))
        for a, q, name in rows
    ]


@router.post("/{attempt_id}")
async def save(attempt_id: int, data: Submission, employee=employee_dependency):
    db, actor = employee
    attempt = await db.scalar(
        select(Attempt).where(Attempt.id == attempt_id, Attempt.worker_id == actor.id).with_for_update()
    )
    if not attempt:
        raise HTTPException(404)
    if attempt.score is not None or attempt.version != data.version:
        raise HTTPException(409)
    quiz = await db.get(Quiz, attempt.quiz_id)
    if len(data.answers) != len(quiz.questions):
        raise HTTPException(422)
    score = 0
    for answer, question in zip(data.answers, quiz.questions, strict=True):
        if answer is None and not data.finish:
            continue
        if answer is None or not 0 <= answer < len(question["options"]):
            raise HTTPException(422)
        score += answer == question["correct"]
    attempt.answers = data.answers
    attempt.version += 1
    if data.finish:
        attempt.score = score
    await db.commit()
    return {"ok": True}
