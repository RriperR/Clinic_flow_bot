from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, Field, StrictInt, StringConstraints

from app.application import quizzes as use_cases
from app.infrastructure.db.quizzes_store import SqlQuizzesStore
from app.web_access import employee_dependency, manager_dependency

router = APIRouter(prefix="/api/quizzes")
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
Choice = StrictInt | Annotated[list[StrictInt], Field(min_length=1, max_length=8)]


class Question(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    options: list[Label] = Field(min_length=2, max_length=8)
    correct: Choice


class Recipients(BaseModel):
    workers: set[StrictInt] = Field(min_length=1, max_length=500)


class Launch(BaseModel):
    # Older clients still submit recipients together with the questions.
    workers: set[StrictInt] = Field(default_factory=set, max_length=500)
    title: Label
    questions: list[Question] = Field(min_length=1, max_length=50)


class Edit(BaseModel):
    title: Label
    questions: list[Question] = Field(min_length=1, max_length=50)
    version: str = Field(min_length=64, max_length=64)


class Submission(BaseModel):
    answers: list[Choice | None] = Field(max_length=50)
    finish: bool = Field(strict=True)
    version: StrictInt


@router.post("")
async def launch(data: Launch, employee=manager_dependency):
    db, actor = employee
    return await use_cases.launch(SqlQuizzesStore(db), actor, data)


@router.post("/{quiz_id}/assign")
async def extend(quiz_id: int, data: Recipients, employee=manager_dependency):
    db, actor = employee
    return await use_cases.extend(SqlQuizzesStore(db), actor, quiz_id, data)


@router.get("")
async def assigned(employee=employee_dependency):
    db, actor = employee
    return await use_cases.assigned(
        SqlQuizzesStore(db),
        actor,
    )


@router.get("/pending")
async def pending(employee=employee_dependency):
    db, actor = employee
    return await use_cases.summaries(SqlQuizzesStore(db), actor.id, pending_only=True)


@router.get("/worker/{worker_id}")
async def worker_results(worker_id: int, employee=manager_dependency):
    db, _ = employee
    return await use_cases.summaries(SqlQuizzesStore(db), worker_id)


@router.get("/results")
async def results(grouped: bool = False, employee=manager_dependency):
    db, actor = employee
    return await use_cases.results(SqlQuizzesStore(db), actor, grouped)


@router.get("/{quiz_id}/preview")
async def preview(quiz_id: int, employee=manager_dependency):
    db, actor = employee
    return await use_cases.preview(SqlQuizzesStore(db), actor, quiz_id)


@router.get("/{quiz_id}/template")
async def template(quiz_id: int, editing: bool = False, employee=manager_dependency):
    db, actor = employee
    return await use_cases.template(SqlQuizzesStore(db), actor, quiz_id, editing)


@router.post("/{quiz_id}/edit")
async def edit(quiz_id: int, data: Edit, employee=manager_dependency):
    db, actor = employee
    return await use_cases.edit(SqlQuizzesStore(db), actor, quiz_id, data)


@router.get("/results/{attempt_id}")
async def review(attempt_id: int, employee=manager_dependency):
    db, actor = employee
    return await use_cases.review(SqlQuizzesStore(db), actor, attempt_id)


@router.post("/{quiz_id}/archive")
async def archive(quiz_id: int, archived: bool, employee=manager_dependency):
    db, actor = employee
    return await use_cases.archive(SqlQuizzesStore(db), actor, quiz_id, archived)


@router.post("/attempts/{attempt_id}/cancel")
async def cancel(attempt_id: int, employee=manager_dependency):
    db, actor = employee
    return await use_cases.cancel(SqlQuizzesStore(db), actor, attempt_id)


@router.post("/{attempt_id}")
async def save(attempt_id: int, data: Submission, employee=employee_dependency):
    db, actor = employee
    return await use_cases.save(SqlQuizzesStore(db), actor, attempt_id, data)
