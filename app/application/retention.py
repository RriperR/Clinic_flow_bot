from datetime import datetime
from typing import Protocol
from zoneinfo import ZoneInfo

from app.application.media import AttachmentStorage


class RetentionStore(Protocol):
    async def expire_audit(self, cutoff: datetime) -> None: ...
    async def expire_batch(self, cutoff: datetime) -> bool: ...
    async def pending(self, cursor: str) -> tuple[list[str], set[str]]: ...
    async def complete(self, completed: list[str]) -> None: ...


MOSCOW = ZoneInfo("Europe/Moscow")


def year_ago(now):
    try:
        return now.replace(year=now.year - 1)
    except ValueError:
        return now.replace(year=now.year - 1, day=28)


async def expire(store: RetentionStore, now: datetime):
    cutoff = year_ago(now.astimezone(MOSCOW))
    await store.expire_audit(cutoff)
    while await store.expire_batch(cutoff):
        pass


async def drain(store: RetentionStore, storage: AttachmentStorage):
    # A missing object is already deleted. Storage failures leave the key for the next run.
    cursor = ""
    failed = 0
    while True:
        keys, protected = await store.pending(cursor)
        if not keys:
            break
        completed = []
        for key in keys:
            try:
                if key not in protected:
                    await storage.delete(key)
                completed.append(key)
            except Exception:
                failed += 1
        await store.complete(completed)
        cursor = keys[-1]
    if failed:
        raise RuntimeError(f"Pending instrument photo deletions: {failed}")
