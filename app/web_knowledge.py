from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app import attachments, pdf_reader
from app.application import articles as use_cases
from app.infrastructure.db.knowledge_store import SqlKnowledgeStore
from app.presentation.downloads import download as download_response
from app.web_access import employee_dependency, manager_dependency

router = APIRouter(prefix="/api/knowledge")


class Heading(BaseModel):
    title: str = Field(min_length=1, max_length=500)


class Rename(Heading):
    previous: str


class Search(BaseModel):
    query: str = Field(min_length=1, max_length=500)


@router.post("/search")
async def search(data: Search, employee=employee_dependency):
    db, _ = employee
    return await use_cases.search(SqlKnowledgeStore(db), data.query)


@router.post("/sections/{section_id}")
async def rename(section_id: int, data: Rename, employee=manager_dependency):
    db, actor = employee
    return await use_cases.rename_section(SqlKnowledgeStore(db), actor, section_id, data)


class Block(BaseModel):
    markdown: bool | None = None
    id: int | None = None
    title: str | None = None
    item_number: str | None = None
    text: str | None = None
    extra: str | None = None


class ArticleEdit(Heading):
    section_id: int
    id: int | None = None
    version: str | None = None
    items: list[Block] = Field(min_length=1)


class Visibility(BaseModel):
    active: bool
    version: str | None = None


@router.get("")
async def index(employee=employee_dependency):
    db, actor = employee
    return await use_cases.index(
        SqlKnowledgeStore(db),
        actor,
    )


@router.post("/sections")
async def create_section(data: Heading, employee=manager_dependency):
    db, actor = employee
    return await use_cases.create_section(SqlKnowledgeStore(db), actor, data)


@router.get("/articles/{article_id}")
async def read_article(article_id: int, employee=employee_dependency):
    db, actor = employee
    return await use_cases.read_article(SqlKnowledgeStore(db), actor, article_id)


@router.post("/articles")
async def save_article(data: ArticleEdit, employee=manager_dependency):
    db, actor = employee
    return await use_cases.save_article(SqlKnowledgeStore(db), actor, data)


@router.post("/articles/{article_id}/files")
async def upload(article_id: int, name: str, request: Request, employee=manager_dependency):
    db, actor = employee
    return await use_cases.upload(
        SqlKnowledgeStore(db),
        actor,
        article_id,
        name,
        request.headers.get("content-type", ""),
        request.stream(),
        attachments.staged,
        pdf_reader.index,
    )


@router.get("/files/{key}")
async def download(key: str, employee=employee_dependency):
    db, actor = employee
    mime, name = await use_cases.download(SqlKnowledgeStore(db), actor, key)
    return await download_response(attachments.storage, key, mime, name)


@router.get("/archive")
async def archived(employee=manager_dependency):
    db, actor = employee
    return await use_cases.archived(
        SqlKnowledgeStore(db),
        actor,
    )


@router.post("/articles/{article_id}/visibility")
async def visibility(article_id: int, data: Visibility, employee=manager_dependency):
    db, actor = employee
    return await use_cases.visibility(SqlKnowledgeStore(db), actor, article_id, data)


@router.post("/articles/{article_id}/files/{key}/remove")
async def remove_file(article_id: int, key: str, employee=manager_dependency):
    db, actor = employee
    return await use_cases.remove_file(SqlKnowledgeStore(db), actor, article_id, key, attachments.storage.delete)
