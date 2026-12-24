import logging
from typing import Protocol

from app.application import errors
from app.application.media import PhotoUploads
from app.application.store import Transaction


class AvatarsStore(Transaction, Protocol):
    async def visible(self, key): ...
    async def lock_worker(self, worker_id): ...


async def photo(store: AvatarsStore, actor, key):
    if not await store.visible(key):
        raise errors.MissingError
    return key


async def change_photo(store: AvatarsStore, actor, data, media: PhotoUploads):
    raw = media.jpeg(data.image) if data.image is not None else None
    worker = await store.lock_worker(actor.id)
    if worker is None:
        raise errors.DeniedError()
    old = worker.avatar_key

    async def save(key):
        worker.avatar_key = key
        store.audit(worker.id, "staff.avatar" if key else "staff.avatar_remove", worker.id)
        await store.commit()

    if raw is not None:
        async with media.staged(media.single_chunk(raw)) as key:
            await save(key)
    elif old:
        await save(None)
    if old:
        try:
            await media.storage.delete(old)
        except (OSError, errors.ApplicationError):
            logging.getLogger(__name__).warning("Could not remove obsolete avatar")
    return {"ok": True}
