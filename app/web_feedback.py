from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.application.surveys.flow_use_case import SurveyFlowService
from app.infrastructure.db.mappers import to_pair_entity, to_survey_entity
from app.infrastructure.db.models import Pair, Survey, Worker
from app.infrastructure.db.repositories import (
    SqlAlchemyAnswerRepository,
    SqlAlchemyPairRepository,
    SqlAlchemySurveyRepository,
    SqlAlchemyWorkerRepository,
)
from app.staff import employee_dependency

router = APIRouter(prefix="/api/feedback")
flow = SurveyFlowService(
    SqlAlchemyWorkerRepository(), SqlAlchemyPairRepository(), SqlAlchemySurveyRepository(), SqlAlchemyAnswerRepository()
)


class Reply(BaseModel):
    survey_id: int
    answers: list[str] = Field(min_length=5, max_length=5)


async def pending(db, worker):
    # Existing imports identify a respondent by name. Never disclose a namesake's assignments.
    owners = list(await db.scalars(select(Worker.id).where(Worker.full_name == worker.full_name)))
    if not worker.full_name or owners != [worker.id]:
        return []
    rows = await db.execute(
        select(Pair, Survey)
        .join(Survey, Pair.survey == Survey.speciality)
        .where(Pair.subject == worker.full_name, Pair.date == date.today(), Pair.status.in_(("ready", "in_progress")))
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
        dict(id=p.id, colleague=p.object, title=p.survey, survey_id=s.id, questions=questions(s))
        for p, s in await pending(*employee)
    ]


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
