from base64 import b64decode
from binascii import Error
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.application.instruments.transfer_use_case import InstrumentTransferService
from app.infrastructure.db.models import Cabinet, Instrument, InstrumentMove, MovePhotos
from app.infrastructure.db.repositories import (
    SqlAlchemyCabinetRepository,
    SqlAlchemyInstrumentMoveRepository,
    SqlAlchemyInstrumentRepository,
)
from app.web_access import employee_dependency

router = APIRouter(prefix="/api/instruments")
service = InstrumentTransferService(
    SqlAlchemyCabinetRepository(), SqlAlchemyInstrumentRepository(), SqlAlchemyInstrumentMoveRepository()
)


class Transfer(BaseModel):
    instrument: int
    source: int
    target: int
    before: str = Field(max_length=4000000)
    after: str = Field(max_length=4000000)


def jpeg(value):
    try:
        raw = b64decode(value, validate=True)
    except (ValueError, Error) as exc:
        raise HTTPException(422) from exc
    if not raw.startswith(b"\xff\xd8\xff") or not raw.endswith(b"\xff\xd9"):
        raise HTTPException(422)
    return raw


@router.get("")
async def inventory(employee=employee_dependency):
    db, _ = employee
    cabinets = {c.id: c for c in await db.scalars(select(Cabinet))}
    instruments = {i.id: i for i in await db.scalars(select(Instrument).order_by(Instrument.name))}
    sterilization = await service.get_sterilization_cabinet()
    items = []
    for item in instruments.values():
        source = cabinets.get(item.cabinet_id)
        if not item.is_active or not source or not source.is_active:
            continue
        target = sterilization
        if target and source.id == target.id:
            last = await service.get_last_move_for_instrument(item.id)
            target = cabinets.get(last.from_cabinet_id) if last and last.to_cabinet_id == source.id else None
        items.append(
            dict(
                id=item.id,
                name=item.name,
                source=source.id,
                room=source.name,
                target=target.id if target and target.is_active else None,
                destination=target.name if target and target.is_active else None,
            )
        )
    history = []
    rows = await db.execute(
        select(InstrumentMove, MovePhotos.move_id).outerjoin(MovePhotos).order_by(InstrumentMove.id.desc()).limit(10)
    )
    for move, photo in rows:
        history.append(
            dict(
                id=move.id,
                name=getattr(instruments.get(move.instrument_id), "name", "Инструмент"),
                room=getattr(cabinets.get(move.from_cabinet_id), "name", "—"),
                destination=getattr(cabinets.get(move.to_cabinet_id), "name", "—"),
                date=move.moved_at.strftime("%d.%m.%Y %H:%M") if move.moved_at else "",
                photos=photo is not None,
            )
        )
    return {"items": items, "history": history}


@router.post("")
async def transfer(data: Transfer, employee=employee_dependency):
    _, actor = employee
    photos = (actor.id, jpeg(data.before), jpeg(data.after))
    ok = await service.transfer_instrument(
        data.instrument, data.source, data.target, "", "", actor.chat_id or "", photos=photos
    )
    if not ok:
        raise HTTPException(409)
    return {"ok": True}


@router.get("/{move_id}/{side}")
async def photo(move_id: int, side: Literal["before", "after"], employee=employee_dependency):
    db, _ = employee
    raw = await db.scalar(select(getattr(MovePhotos, side)).where(MovePhotos.move_id == move_id))
    if not raw:
        raise HTTPException(404)
    return Response(raw, media_type="image/jpeg", headers={"X-Content-Type-Options": "nosniff"})
