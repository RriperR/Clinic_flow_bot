from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.application import assistant as use_cases
from app.config import LlmSettings
from app.infrastructure.db.assistant_store import SqlAssistantStore
from app.infrastructure.db.search import library
from app.infrastructure.llm.gateway import OpenAICompatibleLlmClient
from app.web_access import employee_dependency, manager_dependency

router = APIRouter(prefix="/api/assistant")


class Question(BaseModel):
    chat_id: str | None = Field(default=None, pattern=r"^(legacy|new|[0-9a-f]{32})$")
    text: str = Field(min_length=2, max_length=1000, pattern=r"\S")


settings = LlmSettings()


@router.get("/chats")
async def chats(employee=employee_dependency):
    db, actor = employee
    return await use_cases.chats(SqlAssistantStore(db), actor)


@router.get("/history")
async def history(chat_id: str = "legacy", employee=employee_dependency):
    db, actor = employee
    return await use_cases.history(
        SqlAssistantStore(db),
        actor,
        chat_id,
    )


@router.post("/clear")
async def clear(chat_id: str = "legacy", employee=employee_dependency):
    db, actor = employee
    return await use_cases.clear(
        SqlAssistantStore(db),
        actor,
        chat_id,
    )


@router.get("/gaps")
async def gaps(employee=manager_dependency):
    db, actor = employee
    return await use_cases.gaps(
        SqlAssistantStore(db),
        actor,
    )


@router.post("/gaps/{gap_id}/resolve")
async def resolve(gap_id: int, employee=manager_dependency):
    db, actor = employee
    return await use_cases.resolve(SqlAssistantStore(db), actor, gap_id)


@router.post("")
async def ask(data: Question, employee=employee_dependency):
    db, actor = employee
    return await use_cases.ask(
        SqlAssistantStore(db),
        actor,
        data,
        OpenAICompatibleLlmClient(settings) if settings.api_key and settings.base_url and settings.model else None,
        library,
    )
