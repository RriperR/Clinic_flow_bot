from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app import attachments
from app.application import inventory as use_cases
from app.application.instruments.transfer_use_case import InstrumentTransferService
from app.infrastructure.db.instruments_store import SqlInstrumentsStore
from app.infrastructure.db.repositories import (
    SqlAlchemyCabinetRepository,
    SqlAlchemyInstrumentMoveRepository,
    SqlAlchemyInstrumentRepository,
)
from app.presentation.downloads import download as download_response
from app.web_access import employee_dependency

router = APIRouter(prefix="/api/instruments")


class Transfer(BaseModel):
    instrument: int
    source: int
    target: int
    before: str = Field(max_length=4000000)
    after: str = Field(max_length=4000000)


service = InstrumentTransferService(
    SqlAlchemyCabinetRepository(), SqlAlchemyInstrumentRepository(), SqlAlchemyInstrumentMoveRepository()
)


@router.get("")
async def inventory(employee=employee_dependency):
    db, actor = employee
    return await use_cases.inventory(
        SqlInstrumentsStore(db),
        actor,
    )


@router.post("")
async def transfer(data: Transfer, employee=employee_dependency):
    db, actor = employee
    return await use_cases.transfer(SqlInstrumentsStore(db), actor, data, attachments, service)


@router.get("/{move_id}/{side}")
async def photo(move_id: int, side: Literal["before", "after"], employee=employee_dependency):
    db, actor = employee
    key = await use_cases.photo(SqlInstrumentsStore(db), actor, move_id, side)
    return await download_response(attachments.storage, key, "image/jpeg")
