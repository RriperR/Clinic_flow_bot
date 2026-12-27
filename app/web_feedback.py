from datetime import date

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.application import feedback as use_cases
from app.application.surveys.flow_use_case import SurveyFlowService
from app.infrastructure.db.feedback_store import SqlFeedbackStore
from app.infrastructure.db.repositories import (
    SqlAlchemyAnswerRepository,
    SqlAlchemyPairRepository,
    SqlAlchemySurveyRepository,
    SqlAlchemyWorkerRepository,
)
from app.web_access import admin_dependency, employee_dependency, manager_dependency

router = APIRouter(prefix="/api/feedback")


class Reply(BaseModel):
    survey_id: int
    answers: list[str] = Field(min_length=5, max_length=5)


class Selection(BaseModel):
    shifts: set[int] = Field(min_length=1, max_length=500)
    for_doctor: int
    for_assistant: int


class Template(BaseModel):
    title: str = Field(max_length=100)
    questions: list[str] = Field(min_length=5, max_length=5)
    ratings: list[bool] = Field(min_length=5, max_length=5)


class JournalFilter(BaseModel):
    author: str = Field("", max_length=255)
    recipient: str = Field("", max_length=255)
    author_id: int | None = None
    recipient_id: int | None = None
    start: date | None = None
    end: date | None = None
    before: int | None = None


flow = SurveyFlowService(
    SqlAlchemyWorkerRepository(), SqlAlchemyPairRepository(), SqlAlchemySurveyRepository(), SqlAlchemyAnswerRepository()
)


@router.get("/count")
async def pending_count(employee=employee_dependency):
    db, actor = employee
    return await use_cases.pending_count(
        SqlFeedbackStore(db),
        actor,
    )


@router.get("")
async def assignments(employee=employee_dependency):
    db, actor = employee
    return await use_cases.assignments(
        SqlFeedbackStore(db),
        actor,
    )


@router.post("/templates")
async def create_template(data: Template, employee=manager_dependency):
    db, actor = employee
    return await use_cases.create_template(SqlFeedbackStore(db), actor, data)


@router.get("/preview")
async def preview(employee=manager_dependency):
    db, actor = employee
    return await use_cases.preview(
        SqlFeedbackStore(db),
        actor,
    )


@router.post("/assign")
async def assign(data: Selection, employee=manager_dependency):
    db, actor = employee
    return await use_cases.assign(SqlFeedbackStore(db), actor, data)


@router.get("/summary")
async def summary(worker_id: int | None = None, employee=employee_dependency):
    db, actor = employee
    return await use_cases.summary(SqlFeedbackStore(db), actor, worker_id)


@router.post("/journal")
async def journal(filters: JournalFilter, employee=admin_dependency):
    db, actor = employee
    return await use_cases.journal(SqlFeedbackStore(db), actor, filters)


@router.post("/{pair_id}")
async def submit(pair_id: int, data: Reply, employee=employee_dependency):
    db, actor = employee
    return await use_cases.submit(SqlFeedbackStore(db), actor, pair_id, data, flow)
