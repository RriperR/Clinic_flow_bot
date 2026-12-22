from base64 import b64decode
from binascii import Error
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app import attachments
from app.application.instruments.transfer_use_case import InstrumentTransferService
from app.domain.instruments.entities import MovePhotoKeys
from app.infrastructure.db.models import Cabinet, Instrument, InstrumentMove, MovePhotos
from app.infrastructure.db.repositories import (
    SqlAlchemyCabinetRepository,
    SqlAlchemyInstrumentMoveRepository,
    SqlAlchemyInstrumentRepository,
)
from app.infrastructure.db.sterilization import rooms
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
    sterilization = await rooms(db)
    last_moves = {}
    if sterilization:
        # Use the same session even when many instruments are awaiting return.
        latest = select(func.max(InstrumentMove.id)).group_by(InstrumentMove.instrument_id)
        rows = await db.scalars(select(InstrumentMove).where(InstrumentMove.id.in_(latest)))
        last_moves = {move.instrument_id: move for move in rows}
    items = []
    for item in instruments.values():
        source = cabinets.get(item.cabinet_id)
        if not item.is_active or not source or not source.is_active:
            continue
        routes = {k: v for k, v in sterilization.items() if cabinets[k].branch_id == source.branch_id}
        if source.id in sterilization:
            last = last_moves.get(item.id)
            origin = cabinets.get(last.from_cabinet_id) if last and last.to_cabinet_id == source.id else None
            routes = {origin.id: origin.name} if origin and origin.is_active and origin.id not in sterilization else {}
        target = next(iter(routes)) if len(routes) == 1 else None
        items.append(
            dict(
                id=item.id,
                name=item.name,
                source=source.id,
                room=source.name,
                target=target,
                destination=routes.get(target),
                destinations=[dict(id=i, name=n) for i, n in routes.items()],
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
    db, actor = employee
    worker_id, chat_id = actor.id, actor.chat_id or ""
    # Release the authentication read before file I/O and the service's own transaction.
    await db.rollback()
    before, after = jpeg(data.before), jpeg(data.after)
    async with (
        attachments.staged(attachments.single_chunk(before)) as before_key,
        attachments.staged(attachments.single_chunk(after)) as after_key,
    ):
        photos = MovePhotoKeys(worker_id=worker_id, before_key=before_key, after_key=after_key)
        ok = await service.transfer_instrument(
            data.instrument, data.source, data.target, "", "", chat_id, photos=photos
        )
        if not ok:
            raise HTTPException(409)
    return {"ok": True}


@router.get("/{move_id}/{side}")
async def photo(move_id: int, side: Literal["before", "after"], employee=employee_dependency):
    db, _ = employee
    column = MovePhotos.before_key if side == "before" else MovePhotos.after_key
    key = await db.scalar(select(column).where(MovePhotos.move_id == move_id))
    if not key:
        raise HTTPException(404)
    await db.rollback()
    return await attachments.storage.download(key, "image/jpeg")
