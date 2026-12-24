from typing import Protocol

from app.application import errors
from app.application.media import PhotoUploads
from app.application.store import Transaction
from app.domain.instruments.entities import MovePhotoKeys


class InstrumentsStore(Transaction, Protocol):
    async def inventory(self): ...
    async def photo(self, move_id, side): ...


async def inventory(
    store: InstrumentsStore,
    actor,
):
    cabinets, instruments, sterilization, last_moves, rows = await store.inventory()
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


async def transfer(store: InstrumentsStore, actor, data, media: PhotoUploads, service):
    worker_id, chat_id = actor.id, actor.chat_id or ""
    # Release the authentication read before file I/O and the service's own transaction.
    await store.release()
    before, after = media.jpeg(data.before), media.jpeg(data.after)
    async with (
        media.staged(media.single_chunk(before)) as before_key,
        media.staged(media.single_chunk(after)) as after_key,
    ):
        photos = MovePhotoKeys(worker_id=worker_id, before_key=before_key, after_key=after_key)
        ok = await service.transfer_instrument(
            data.instrument, data.source, data.target, "", "", chat_id, photos=photos
        )
        if not ok:
            raise errors.ConflictError()
    return {"ok": True}


async def photo(store: InstrumentsStore, actor, move_id, side):
    key = await store.photo(move_id, side)
    if not key:
        raise errors.MissingError
    await store.release()
    return key
