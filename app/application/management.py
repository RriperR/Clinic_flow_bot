from datetime import date, datetime
from typing import Protocol

from app.application import errors
from app.application.instruments.transfer_use_case import InstrumentTransferService
from app.application.store import Transaction
from app.domain.workers.roles import MAIN_BRANCH
from app.text_utils import name_key, normalize_text

STERILE = normalize_text(InstrumentTransferService.STERILIZATION_CABINET_NAME)


class AdminStore(Transaction, Protocol):
    def fixed_admins(self): ...
    async def legacy_admins(self): ...
    async def holders(self): ...
    async def workers(self): ...
    async def rooms(self): ...
    async def items(self): ...
    async def aliases(self): ...
    async def branches(self): ...
    async def lock_worker(self, worker_id): ...
    async def admin(self, worker): ...
    async def branch(self, branch_id): ...
    async def room_names(self, exclude): ...
    async def sterile(self): ...
    async def room(self, room_id, lock=False): ...
    async def has_instruments(self, room_id): ...
    def grant(self, worker_id, chat_id, added_at): ...
    async def lock_sterile(self): ...
    async def new_sterile(self, name, branch_id): ...
    async def clear_aliases(self, room_id): ...
    def add_aliases(self, room_id, labels): ...
    def new_entry(self, room): ...
    async def lock_entry(self, room, entry_id): ...
    async def room_alias(self, room_id): ...
    async def room_shift(self, room_id, since=None): ...
    async def peers(self, room, obj): ...
    def add_entry(self, obj): ...
    async def has_moves(self, room, entry_id): ...
    async def awaiting_return(self, room_id): ...
    async def events(self, before, limit): ...
    async def names(self, actors): ...


async def overview(
    store: AdminStore,
    actor,
):
    fixed = store.fixed_admins()
    admins = fixed.union(await store.legacy_admins())
    holders = set(await store.holders())
    workers = await store.workers()
    people = [
        dict(
            id=w.id,
            name=w.full_name,
            admin=w.id in holders or w.chat_id in admins,
            locked=w.id == actor.id or w.chat_id in fixed,
        )
        for w in workers
    ]
    sterile = await store.sterile()
    aliases = {i: [] for i in sterile}
    for alias in await store.aliases():
        if alias.cabinet_id in aliases:
            aliases[alias.cabinet_id].append(alias.label)
    rooms = await store.rooms()
    items = await store.items()
    return dict(
        branches=[dict(id=b.id, name=b.name) for b in await store.branches()],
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


async def rights(store: AdminStore, actor, worker_id, grant):
    worker = await store.lock_worker(worker_id)
    if not worker or not worker.active_employee:
        raise errors.MissingError()
    if actor.id == worker.id or worker.chat_id in store.fixed_admins():
        raise errors.DeniedError()
    if bool((actor.chat_id or "").startswith("demo-")) != bool((worker.chat_id or "").startswith("demo-")):
        raise errors.DeniedError()
    admin = await store.admin(worker)
    if grant != bool(admin):
        store.audit(actor.id, "admin.grant" if grant else "admin.revoke", worker.id)
    if grant and not admin:
        store.grant(worker.id, worker.chat_id or None, datetime.now())
    if not grant and admin:
        await store.remove(admin)
    await store.commit()
    return {"ok": True}


async def selected_branch(store: AdminStore, actor, branch_id):
    if branch_id is not None and not await store.branch(branch_id):
        raise errors.InvalidInputError()
    return branch_id if branch_id is not None else MAIN_BRANCH


async def configure_room(store: AdminStore, actor, data):
    name = " ".join(data.name.split())
    labels = {name_key(value): value.strip() for value in data.aliases}
    if not name or any(not k or len(k) > 80 or k.startswith("#") for k in labels):
        raise errors.InvalidInputError()
    existing = await store.lock_sterile()
    if data.id is not None and data.id not in existing:
        raise errors.MissingError()
    if data.id is not None and normalize_text(existing[data.id]) == STERILE and name != existing[data.id]:
        raise errors.ConflictError()
    taken = {name_key(n) for i, n in existing.items() if i != data.id}
    taken.update(a.key for a in await store.aliases() if a.cabinet_id != data.id)
    if taken.intersection({name_key(name), *labels}) or any(
        name_key(other) == name_key(name) for other in await store.room_names(data.id)
    ):
        raise errors.ConflictError()
    if data.id is None:
        cabinet = await store.new_sterile(name, await selected_branch(store, actor, data.branch_id))
    else:
        cabinet = await store.room(data.id)
        cabinet.name = name
        await store.clear_aliases(cabinet.id)
    store.add_aliases(cabinet.id, labels)
    store.audit(actor.id, "room.create" if data.id is None else "room.update", cabinet.id)
    await store.commit()
    return {"ok": True}


async def catalog(store: AdminStore, actor, data):
    sterile = await store.sterile()
    room = data.kind == "room"
    name = " ".join(data.name.split())
    if data.action == "create":
        obj = store.new_entry(room)
        if room:
            obj.branch_id = await selected_branch(store, actor, data.branch_id)
        if not room:
            parent = await store.room(data.room, lock=True) if data.room is not None else None
            if not parent or not parent.is_active or parent.id in sterile:
                raise errors.ConflictError()
            obj.cabinet_id = parent.id
    else:
        obj = await store.lock_entry(room, data.id) if data.id is not None else None
        if not obj:
            raise errors.MissingError()
        if (
            room
            and data.action == "delete"
            and (await store.room_alias(obj.id) is not None or await store.room_shift(obj.id) is not None)
        ):
            raise errors.ConflictError()
        if room and obj.id in sterile and data.action in {"rename", "delete"}:
            raise errors.ConflictError()
        if room and data.action == "archive" and (await store.room_shift(obj.id, date.today()) is not None):
            raise errors.ConflictError()
        if room and normalize_text(obj.name) == STERILE and data.action != "restore":
            raise errors.ConflictError()
    if data.action in ("create", "rename"):
        if not name or (room and normalize_text(name) == STERILE):
            raise errors.InvalidInputError()
        if any(normalize_text(r.name) == normalize_text(name) for r in await store.peers(room, obj)):
            raise errors.ConflictError()
        obj.name = name
        store.add_entry(obj)
    elif data.action == "restore":
        if not room:
            parent = await store.room(obj.cabinet_id)
            if not parent or not parent.is_active:
                raise errors.ConflictError()
        obj.is_active = True
    else:
        if room:
            if await store.has_instruments(obj.id) is not None:
                raise errors.ConflictError()
        else:
            parent = await store.room(obj.cabinet_id)
            if parent and parent.id in sterile:
                raise errors.ConflictError()
        if data.action == "delete":
            if obj.is_active or await store.has_moves(room, obj.id) is not None:
                raise errors.ConflictError()
            await store.remove(obj)
        else:
            # A set in sterilization must still have a return destination.
            if room and await store.awaiting_return(obj.id) is not None:
                raise errors.ConflictError()
            obj.is_active = False
    await store.flush()
    store.audit(actor.id, f"{data.kind}.{data.action}", obj.id)
    await store.commit()
    return {"ok": True}


async def audit(store: AdminStore, actor, before):
    events = await store.events(before, 51)
    actors = {e.actor_id for e in events}
    actors.update(e.target_id for e in events if e.action.startswith(("staff.", "admin.")))
    workers = await store.names(actors)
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
