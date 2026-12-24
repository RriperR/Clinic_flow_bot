from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StrictInt, StringConstraints
from sqlalchemy import select

from app.infrastructure.db.audit import record
from app.infrastructure.db.models import Attempt, Quiz, Worker
from app.web_access import employee_dependency, manager_dependency

router = APIRouter(prefix="/api/quizzes")
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]


Choice = StrictInt | Annotated[list[StrictInt], Field(min_length=1, max_length=8)]


def indices(value):
    return [value] if isinstance(value, int) else value


def valid(value, options):
    selected = indices(value)
    return len(set(selected)) == len(selected) and all(0 <= i < len(options) for i in selected)


class Question(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    options: list[Label] = Field(min_length=2, max_length=8)
    correct: Choice


class Recipients(BaseModel):
    workers: set[StrictInt] = Field(min_length=1, max_length=500)


class Launch(Recipients):
    title: Label
    questions: list[Question] = Field(min_length=1, max_length=50)


class Submission(BaseModel):
    answers: list[Choice | None] = Field(max_length=50)
    finish: bool = Field(strict=True)
    version: StrictInt


@router.post("")
async def launch(data: Launch, employee=manager_dependency):
    db, actor = employee
    for q in data.questions:
        if not valid(q.correct, q.options) or len(set(q.options)) != len(q.options):
            raise HTTPException(422)
    quiz = Quiz(title=data.title, questions=[q.model_dump() for q in data.questions], creator_id=actor.id)
    db.add(quiz)
    await db.flush()
    record(db, actor.id, "quiz.create", quiz.id, recipients=len(data.workers))
    return await assign(db, quiz, data.workers)


async def assign(db, quiz, workers):
    active = await db.scalars(select(Worker.id).where(Worker.active_employee, Worker.id.in_(workers)))
    if set(active) != workers:
        raise HTTPException(422)
    for worker_id in workers:
        db.add(Attempt(quiz_id=quiz.id, worker_id=worker_id, answers=[None] * len(quiz.questions)))
    await db.commit()
    return {"ok": True}


@router.post("/{quiz_id}/assign")
async def extend(quiz_id: int, data: Recipients, employee=manager_dependency):
    db, actor = employee
    quiz = await db.get(Quiz, quiz_id, with_for_update=True)
    if not quiz:
        raise HTTPException(404)
    if quiz.archived:
        raise HTTPException(409)
    existing = await db.scalar(
        select(Attempt.id).where(Attempt.quiz_id == quiz_id, Attempt.worker_id.in_(data.workers)).limit(1)
    )
    if existing is not None:
        raise HTTPException(409)
    record(db, actor.id, "quiz.assign", quiz.id, recipients=len(data.workers))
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
            score=a.score,
            questions=[
                dict(text=item["text"], options=item["options"], multiple=len(indices(item["correct"])) > 1)
                for item in q.questions
            ],
        )
        for a, q in rows
    ]


@router.get("/results")
async def results(grouped: bool = False, employee=manager_dependency):
    db, actor = employee
    rows = await db.execute(
        select(Attempt.id, Attempt.worker_id, Attempt.quiz_id, Attempt.score, Attempt.version, Worker.full_name)
        .join(Worker, Attempt.worker_id == Worker.id)
        .where(Worker.active_employee)
        .order_by(Attempt.id.desc())
    )
    quizzes = await db.scalars(select(Quiz).order_by(Quiz.id.desc()))
    groups = {
        q.id: dict(id=q.id, title=q.title, archived=q.archived, total=len(q.questions), results=[], locked=False)
        for q in quizzes
    }
    items = []
    for row in rows:
        group = groups.get(row.quiz_id)
        if not group:
            continue
        if row.worker_id == actor.id and row.score is None:
            group["locked"] = True
        item = dict(
            id=row.id,
            worker=row.worker_id,
            title=group["title"],
            quiz=row.quiz_id,
            name=row.full_name,
            score=row.score,
            total=group["total"],
            started=row.version > 0 or row.score is not None,
        )
        group["results"].append(item)
        items.append(item)
    return list(groups.values()) if grouped else items


async def answer_key(db, quiz_id, actor_id):
    quiz = await db.get(Quiz, quiz_id)
    if not quiz:
        raise HTTPException(404)
    pending = await db.scalar(
        select(Attempt.id).where(Attempt.quiz_id == quiz_id, Attempt.worker_id == actor_id, Attempt.score.is_(None))
    )
    if pending is not None:
        raise HTTPException(403, "Сначала сдайте свой тест")
    return quiz


@router.get("/{quiz_id}/template")
async def template(quiz_id: int, employee=manager_dependency):
    db, actor = employee
    quiz = await answer_key(db, quiz_id, actor.id)
    return dict(title=quiz.title, questions=[{**q, "correct": indices(q["correct"])} for q in quiz.questions])


@router.get("/results/{attempt_id}")
async def review(attempt_id: int, employee=manager_dependency):
    db, actor = employee
    attempt = await db.scalar(
        select(Attempt).join(Worker).where(Attempt.id == attempt_id, Worker.active_employee, Attempt.score.is_not(None))
    )
    if not attempt:
        raise HTTPException(404)
    quiz = await answer_key(db, attempt.quiz_id, actor.id)
    return [
        dict(
            text=q["text"],
            chosen=[q["options"][i] for i in indices(value)],
            correct=[q["options"][i] for i in indices(q["correct"])],
            ok=set(indices(value)) == set(indices(q["correct"])),
        )
        for q, value in zip(quiz.questions, attempt.answers, strict=True)
    ]


@router.post("/{quiz_id}/archive")
async def archive(quiz_id: int, archived: bool, employee=manager_dependency):
    db, actor = employee
    quiz = await db.get(Quiz, quiz_id, with_for_update=True)
    if not quiz:
        raise HTTPException(404)
    quiz.archived = archived
    record(db, actor.id, "quiz.archive" if archived else "quiz.restore", quiz.id)
    await db.commit()
    return {"ok": True}


@router.post("/attempts/{attempt_id}/cancel")
async def cancel(attempt_id: int, employee=manager_dependency):
    db, actor = employee
    attempt = await db.get(Attempt, attempt_id, with_for_update=True)
    if not attempt:
        raise HTTPException(404)
    if attempt.version or attempt.score is not None or any(answer is not None for answer in attempt.answers):
        raise HTTPException(409, "Сотрудник уже начал тест")
    record(db, actor.id, "quiz.cancel", attempt.quiz_id, worker_id=attempt.worker_id)
    await db.delete(attempt)
    await db.commit()
    return {"ok": True}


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
        if answer is None or not valid(answer, question["options"]):
            raise HTTPException(422)
        expected = set(indices(question["correct"]))
        selected = set(indices(answer))
        if len(expected) == 1 and len(selected) > 1:
            raise HTTPException(422)
        score += selected == expected
    attempt.answers = data.answers
    attempt.version += 1
    if data.finish:
        attempt.score = score
    await db.commit()
    return {"ok": True, "score": score if data.finish else None}
