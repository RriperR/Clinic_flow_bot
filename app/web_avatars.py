"""Self-service profile photos for authenticated clinic employees."""

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app import attachments
from app.infrastructure.db.audit import record
from app.infrastructure.db.models import Worker
from app.web_access import employee_dependency

router = APIRouter(prefix="/api/avatars")


class Photo(BaseModel):
    image: str | None = Field(max_length=350000)


@router.get("/{key}")
async def photo(key: str, employee=employee_dependency):
    db, _ = employee
    if not await db.scalar(select(Worker.id).where(Worker.active_employee, Worker.avatar_key == key)):
        raise HTTPException(404)
    return await attachments.storage.download(key, "image/jpeg")


@router.post("")
async def change_photo(data: Photo, employee=employee_dependency):
    db, actor = employee
    raw = attachments.jpeg(data.image) if data.image is not None else None
    worker = await db.scalar(
        select(Worker)
        .where(Worker.id == actor.id, Worker.active_employee)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if worker is None:
        raise HTTPException(403)
    old = worker.avatar_key

    async def save(key):
        worker.avatar_key = key
        record(db, worker.id, "staff.avatar" if key else "staff.avatar_remove", worker.id)
        await db.commit()

    if raw is not None:
        async with attachments.staged(attachments.single_chunk(raw)) as key:
            await save(key)
    elif old:
        await save(None)
    if old:
        try:
            await attachments.storage.delete(old)
        except (OSError, HTTPException):
            logging.getLogger(__name__).warning("Could not remove obsolete avatar")
    return {"ok": True}
