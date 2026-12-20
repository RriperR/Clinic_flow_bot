import hashlib
import json
from pathlib import Path
from uuid import uuid4

import anyio
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.infrastructure.db.audit import record
from app.infrastructure.db.models import ArticleFile, KnowledgeItem, KnowledgeManipulation, KnowledgeSection
from app.web_access import employee_dependency, manager_dependency

router = APIRouter(prefix="/api/knowledge")
storage = Path("uploads")
formats = {
    "image/jpeg": b"\xff\xd8\xff",
    "image/png": b"\x89PNG\r\n\x1a\n",
    "application/pdf": b"%PDF-",
    "video/mp4": b"ftyp",
    "video/quicktime": b"ftyp",
    "video/webm": b"\x1aE\xdf\xa3",
}


class Heading(BaseModel):
    title: str = Field(min_length=1, max_length=500)


class Block(BaseModel):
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


async def get_article(db, article_id, lock=False):
    article = await db.get(KnowledgeManipulation, article_id, with_for_update=lock or None)
    if article and article.is_active:
        section = await db.get(KnowledgeSection, article.section_id)
        if section and section.is_active:
            return article
    raise HTTPException(404)


async def contents(db, article):
    items = list(
        await db.scalars(
            select(KnowledgeItem)
            .where(KnowledgeItem.manipulation_id == article.id)
            .order_by(KnowledgeItem.position, KnowledgeItem.id)
        )
    )
    blocks = [Block.model_validate(item, from_attributes=True).model_dump() for item in items]
    version = hashlib.sha256(json.dumps([article.title, blocks]).encode()).hexdigest()
    return items, blocks, version


@router.get("")
async def index(employee=employee_dependency):
    db, _ = employee
    sections = await db.scalars(
        select(KnowledgeSection)
        .where(KnowledgeSection.is_active.is_(True))
        .order_by(KnowledgeSection.position, KnowledgeSection.id)
    )
    result = {s.id: {"id": s.id, "title": s.title, "articles": []} for s in sections}
    articles = await db.scalars(
        select(KnowledgeManipulation)
        .where(KnowledgeManipulation.is_active.is_(True))
        .order_by(KnowledgeManipulation.position, KnowledgeManipulation.id)
    )
    for article in articles:
        if article.section_id in result:
            result[article.section_id]["articles"].append({"id": article.id, "title": article.title})
    return list(result.values())


@router.post("/sections")
async def create_section(data: Heading, employee=manager_dependency):
    db, _ = employee
    if not data.title.strip():
        raise HTTPException(422)
    section = KnowledgeSection(title=data.title.strip())
    db.add(section)
    await db.flush()
    record(db, employee[1].id, "section.create", section.id)
    await db.commit()
    return {"ok": True}


@router.get("/articles/{article_id}")
async def read_article(article_id: int, employee=employee_dependency):
    db, _ = employee
    article = await get_article(db, article_id)
    _, blocks, version = await contents(db, article)
    files = await db.scalars(select(ArticleFile).where(ArticleFile.article_id == article.id))
    return {
        "id": article.id,
        "section_id": article.section_id,
        "title": article.title,
        "items": blocks,
        "version": version,
        "files": [{"id": f.id, "mime": f.mime, "name": f.name} for f in files],
    }


@router.post("/articles")
async def save_article(data: ArticleEdit, employee=manager_dependency):
    db, _ = employee
    section = await db.get(KnowledgeSection, data.section_id)
    if not section or not section.is_active or not data.title.strip():
        raise HTTPException(422)
    existing = []
    if data.id is None:
        article = KnowledgeManipulation(title=data.title.strip(), section_id=section.id)
        db.add(article)
        await db.flush()
    else:
        article = await get_article(db, data.id, lock=True)
        existing, _, version = await contents(db, article)
        if version != data.version or section.id != article.section_id:
            raise HTTPException(409)
        article.title = data.title.strip()
    if [block.id for block in data.items if block.id is not None] != [item.id for item in existing]:
        raise HTTPException(409)
    by_id = {item.id: item for item in existing}
    for pos, block in enumerate(data.items):
        item = by_id.get(block.id) or KnowledgeItem(manipulation_id=article.id)
        item.position = pos
        item.title, item.item_number, item.text, item.extra = block.title, block.item_number, block.text, block.extra
        db.add(item)
    record(db, employee[1].id, "article.create" if data.id is None else "article.update", article.id)
    result = {"id": article.id}
    await db.commit()
    return result


@router.post("/articles/{article_id}/files")
async def upload(article_id: int, name: str, request: Request, employee=manager_dependency):
    db, _ = employee
    await get_article(db, article_id)
    mime = request.headers.get("content-type", "")
    if mime not in formats or not name or len(name) > 255 or not name.isprintable():
        raise HTTPException(415)
    key = uuid4().hex
    storage.mkdir(exist_ok=True)
    path = storage / key
    size = 0
    prefix = b""
    try:
        async with await anyio.open_file(path, "xb") as file:
            async for chunk in request.stream():
                size += len(chunk)
                if size > 100 * 1024 * 1024:
                    raise HTTPException(413)
                prefix += chunk[: 12 - len(prefix)]
                await file.write(chunk)
        if not prefix.startswith(formats[mime], 4 if formats[mime] == b"ftyp" else 0):
            raise HTTPException(415)
        record(db, employee[1].id, "article.upload", article_id)
        db.add(ArticleFile(id=key, article_id=article_id, name=name, mime=mime))
        await db.commit()
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return {"ok": True}


@router.get("/files/{key}")
async def download(key: str, employee=employee_dependency):
    db, _ = employee
    file = await db.get(ArticleFile, key)
    if not file or not (storage / file.id).is_file():
        raise HTTPException(404)
    await get_article(db, file.article_id)
    return FileResponse(
        storage / file.id,
        media_type=file.mime,
        filename=file.name,
        content_disposition_type="attachment" if file.mime == "application/pdf" else "inline",
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.get("/archive")
async def archived(employee=manager_dependency):
    db, _ = employee
    articles = await db.scalars(
        select(KnowledgeManipulation)
        .join(KnowledgeSection, KnowledgeSection.id == KnowledgeManipulation.section_id)
        .where(KnowledgeSection.is_active.is_(True), KnowledgeManipulation.is_active.is_(False))
        .order_by(KnowledgeManipulation.title)
    )
    return [dict(id=a.id, title=a.title) for a in articles]


class Visibility(BaseModel):
    active: bool
    version: str | None = None


@router.post("/articles/{article_id}/visibility")
async def visibility(article_id: int, data: Visibility, employee=manager_dependency):
    db, _ = employee
    article = await db.get(KnowledgeManipulation, article_id, with_for_update=True)
    if not article:
        raise HTTPException(404)
    if article.is_active == data.active or (not data.active and (await contents(db, article))[2] != data.version):
        raise HTTPException(409)
    record(db, employee[1].id, "article.restore" if data.active else "article.archive", article_id)
    article.is_active = data.active
    await db.commit()
    return {"ok": True}


@router.post("/articles/{article_id}/files/{key}/remove")
async def remove_file(article_id: int, key: str, employee=manager_dependency):
    db, _ = employee
    await get_article(db, article_id, lock=True)
    file = await db.get(ArticleFile, key)
    if not file or file.article_id != article_id:
        raise HTTPException(404)
    record(db, employee[1].id, "article.remove_file", article_id)
    await db.delete(file)
    await db.commit()
    (storage / key).unlink(missing_ok=True)
    return {"ok": True}
