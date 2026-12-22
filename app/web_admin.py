from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError

from app.application.instruments.transfer_use_case import InstrumentTransferService
from app.config import BotSettings
from app.domain.workers.roles import MAIN_BRANCH
from app.infrastructure.db.audit import record
from app.infrastructure.db.models import (
    AdminUser,
    AuditEvent,
    Branch,
    Cabinet,
    CabinetAlias,
    Instrument,
    InstrumentMove,
    Shift,
    SterilizationAlias,
    SterilizationRoom,
    Worker,
)
from app.infrastructure.db.sterilization import rooms as sterile_rooms
from app.text_utils import name_key, normalize_text
from app.web_access import admin_dependency, admin_filter

router = APIRouter(prefix="/api/admin")
STERILE = normalize_text(InstrumentTransferService.STERILIZATION_CABINET_NAME)


@router.get("")
async def overview(employee=admin_dependency):
    db, actor = employee
    fixed = set(BotSettings().admin_chat_ids)
    admins = fixed.union(await db.scalars(select(AdminUser.chat_id).where(AdminUser.worker_id.is_(None))))
    holders = set(await db.scalars(select(AdminUser.worker_id)))
    workers = await db.scalars(select(Worker).where(Worker.active_employee).order_by(Worker.full_name))
    people = [
        dict(
            id=w.id,
            name=w.full_name,
            admin=w.id in holders or w.chat_id in admins,
            locked=w.id == actor.id or w.chat_id in fixed,
        )
        for w in workers
    ]
    sterile = await sterile_rooms(db, active=False)
    aliases = {i: [] for i in sterile}
    for alias in await db.scalars(select(SterilizationAlias).order_by(SterilizationAlias.key)):
        if alias.cabinet_id in aliases:
            aliases[alias.cabinet_id].append(alias.label)
    rooms = await db.scalars(select(Cabinet).order_by(Cabinet.name))
    items = await db.scalars(select(Instrument).order_by(Instrument.name))
    return dict(
        branches=[dict(id=b.id, name=b.name) for b in await db.scalars(select(Branch).order_by(Branch.id))],
        people=people,
        rooms=[
            dict(
                id=r.id,
                branch_id=r.branch_id,
                name=r.name,
                active=r.is_active,
                protected=normalize_text(r.name) == STERILE,
                aliases=aliases.get(r.id),
            )
            for r in rooms
        ],
        items=[dict(id=i.id, name=i.name, active=i.is_active, room=i.cabinet_id) for i in items],
    )


@router.post("/rights/{worker_id}")
async def rights(worker_id: int, grant: bool, employee=admin_dependency):
    db, actor = employee
    worker = await db.get(Worker, worker_id, with_for_update=True)
    if not worker or not worker.active_employee:
        raise HTTPException(404)
    if actor.id == worker.id or worker.chat_id in BotSettings().admin_chat_ids:
        raise HTTPException(403)
    if bool((actor.chat_id or "").startswith("demo-")) != bool((worker.chat_id or "").startswith("demo-")):
        raise HTTPException(403)
    admin = await db.scalar(select(AdminUser).where(admin_filter(worker)))
    if grant != bool(admin):
        record(db, actor.id, "admin.grant" if grant else "admin.revoke", worker.id)
    if grant and not admin:
        db.add(AdminUser(worker_id=worker.id, chat_id=worker.chat_id or None, added_at=datetime.now()))
    if not grant and admin:
        await db.delete(admin)
    try:
        await db.commit()
    except IntegrityError as exc:
        raise HTTPException(409) from exc
    return {"ok": True}


async def selected_branch(db, branch_id):
    if branch_id is not None and not await db.get(Branch, branch_id):
        raise HTTPException(422)
    return branch_id if branch_id is not None else MAIN_BRANCH


class RoomConfig(BaseModel):
    branch_id: int | None = None
    id: int | None = None
    name: str = Field(max_length=100)
    aliases: list[str] = Field(default_factory=list, max_length=50)


@router.post("/sterilization")
async def configure_room(data: RoomConfig, employee=admin_dependency):
    db, actor = employee
    name = " ".join(data.name.split())
    labels = {name_key(value): value.strip() for value in data.aliases}
    if not name or any(not k or len(k) > 80 or k.startswith("#") for k in labels):
        raise HTTPException(422)
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(4819021)"))
    existing = await sterile_rooms(db, active=False, lock=True)
    if data.id is not None and data.id not in existing:
        raise HTTPException(404)
    if data.id is not None and normalize_text(existing[data.id]) == STERILE and name != existing[data.id]:
        raise HTTPException(409)
    taken = {name_key(n) for i, n in existing.items() if i != data.id}
    taken.update(a.key for a in await db.scalars(select(SterilizationAlias)) if a.cabinet_id != data.id)
    if taken.intersection({name_key(name), *labels}) or any(
        name_key(other) == name_key(name)
        for other in await db.scalars(select(Cabinet.name).where(Cabinet.id != data.id))
    ):
        raise HTTPException(409)
    if data.id is None:
        cabinet = Cabinet(name=name, is_active=True, branch_id=await selected_branch(db, data.branch_id))
        db.add(cabinet)
        await db.flush()
        db.add(SterilizationRoom(cabinet_id=cabinet.id))
        await db.flush()
    else:
        cabinet = await db.get(Cabinet, data.id)
        cabinet.name = name
        await db.execute(delete(SterilizationAlias).where(SterilizationAlias.cabinet_id == cabinet.id))
    db.add_all(SterilizationAlias(key=k, label=v, cabinet_id=cabinet.id) for k, v in labels.items())
    record(db, actor.id, "room.create" if data.id is None else "room.update", cabinet.id)
    await db.commit()
    return {"ok": True}


class Edit(BaseModel):
    branch_id: int | None = None
    kind: Literal["room", "item"]
    action: Literal["create", "rename", "archive", "restore", "delete"]
    id: int | None = None
    room: int | None = None
    name: str = Field(default="", max_length=150)


@router.post("/catalog")
async def catalog(data: Edit, employee=admin_dependency):
    db, actor = employee
    sterile = await sterile_rooms(db, active=False)
    room = data.kind == "room"
    model = Cabinet if room else Instrument
    name = " ".join(data.name.split())
    if data.action == "create":
        obj = model(is_active=True)
        if room:
            obj.branch_id = await selected_branch(db, data.branch_id)
        if not room:
            parent = await db.get(Cabinet, data.room, with_for_update=True) if data.room is not None else None
            if not parent or not parent.is_active or parent.id in sterile:
                raise HTTPException(409)
            obj.cabinet_id = parent.id
    else:
        obj = await db.get(model, data.id, with_for_update=True) if data.id is not None else None
        if not obj:
            raise HTTPException(404)
        if (
            room
            and data.action == "delete"
            and (
                await db.scalar(select(CabinetAlias.key).where(CabinetAlias.cabinet_id == obj.id).limit(1)) is not None
                or await db.scalar(select(Shift.id).where(Shift.cabinet_id == obj.id).limit(1)) is not None
            )
        ):
            raise HTTPException(409)
        if room and obj.id in sterile and data.action in {"rename", "delete"}:
            raise HTTPException(409)
        if (
            room
            and data.action == "archive"
            and (
                await db.scalar(select(Shift.id).where(Shift.cabinet_id == obj.id, Shift.date >= date.today()).limit(1))
                is not None
            )
        ):
            raise HTTPException(409)
        if room and normalize_text(obj.name) == STERILE and data.action != "restore":
            raise HTTPException(409)
    if data.action in ("create", "rename"):
        if not name or (room and normalize_text(name) == STERILE):
            raise HTTPException(422)
        query = select(model).where(model.id != obj.id)
        if room:
            query = query.where(Cabinet.branch_id == obj.branch_id)
        if not room:
            query = query.where(Instrument.cabinet_id == obj.cabinet_id)
        if any(normalize_text(r.name) == normalize_text(name) for r in await db.scalars(query)):
            raise HTTPException(409)
        obj.name = name
        db.add(obj)
    elif data.action == "restore":
        if not room:
            parent = await db.get(Cabinet, obj.cabinet_id)
            if not parent or not parent.is_active:
                raise HTTPException(409)
        obj.is_active = True
    else:
        if room:
            if await db.scalar(select(Instrument.id).where(Instrument.cabinet_id == obj.id).limit(1)) is not None:
                raise HTTPException(409)
            history = (InstrumentMove.from_cabinet_id == obj.id) | (InstrumentMove.to_cabinet_id == obj.id)
        else:
            parent = await db.get(Cabinet, obj.cabinet_id)
            if parent and parent.id in sterile:
                raise HTTPException(409)
            history = InstrumentMove.instrument_id == obj.id
        if data.action == "delete":
            if obj.is_active or await db.scalar(select(InstrumentMove.id).where(history).limit(1)) is not None:
                raise HTTPException(409)
            await db.delete(obj)
        else:
            if room:
                # A set in sterilization must still have a return destination.
                latest = (
                    select(InstrumentMove.from_cabinet_id)
                    .where(InstrumentMove.instrument_id == Instrument.id)
                    .order_by(InstrumentMove.id.desc())
                    .limit(1)
                    .scalar_subquery()
                )
                if await db.scalar(select(Instrument.id).where(latest == obj.id).limit(1)) is not None:
                    raise HTTPException(409)
            obj.is_active = False
    await db.flush()
    record(db, actor.id, f"{data.kind}.{data.action}", obj.id)
    await db.commit()
    return {"ok": True}


@router.get("/audit")
async def audit(before: int | None = None, employee=admin_dependency):
    db, _ = employee
    query = select(AuditEvent).order_by(AuditEvent.id.desc()).limit(51)
    if before is not None:
        query = query.where(AuditEvent.id < before)
    events = list(await db.scalars(query))
    actors = {e.actor_id for e in events}
    actors.update(e.target_id for e in events if e.action.startswith(("staff.", "admin.")))
    workers = dict((await db.execute(select(Worker.id, Worker.full_name).where(Worker.id.in_(actors)))).all())
    return {
        "more": len(events) > 50,
        "items": [
            dict(
                id=e.id,
                created=e.created,
                source=e.source,
                action=e.action,
                actor=workers.get(e.actor_id),
                actor_id=e.actor_id,
                target_id=e.target_id,
                target=workers.get(e.target_id) if e.action.startswith(("staff.", "admin.")) else None,
                details=e.details,
            )
            for e in events[:50]
        ],
    }
