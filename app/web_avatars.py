from fastapi import APIRouter
from pydantic import BaseModel, Field

from app import attachments
from app.application import avatars as use_cases
from app.infrastructure.db.avatars_store import SqlAvatarsStore
from app.presentation.downloads import download as download_response
from app.web_access import employee_dependency

router = APIRouter(prefix="/api/avatars")


class Photo(BaseModel):
    image: str | None = Field(max_length=350000)


@router.get("/{key}")
async def photo(key: str, employee=employee_dependency):
    db, actor = employee
    await use_cases.photo(SqlAvatarsStore(db), actor, key)
    return await download_response(attachments.storage, key, "image/jpeg")


@router.post("")
async def change_photo(data: Photo, employee=employee_dependency):
    db, actor = employee
    return await use_cases.change_photo(SqlAvatarsStore(db), actor, data, attachments)
