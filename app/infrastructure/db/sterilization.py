"""One physical cabinet may have several labels in the external schedule."""

from sqlalchemy import select

from app.domain.workers.roles import MAIN_BRANCH
from app.infrastructure.db.models import Cabinet, SterilizationAlias, SterilizationRoom
from app.text_utils import name_key


async def rooms(db, *, active=True, lock=False):
    stmt = (
        select(Cabinet).join(SterilizationRoom).where(SterilizationRoom.branch_id == MAIN_BRANCH).order_by(Cabinet.id)
    )
    if active:
        stmt = stmt.where(Cabinet.is_active.is_(True))
    if lock:
        stmt = stmt.with_for_update(of=Cabinet)
    return {room.id: room.name for room in await db.scalars(stmt)}


async def schedule_rooms(db):
    available = await rooms(db)
    candidates = {}
    for room_id, name in available.items():
        candidates.setdefault(name_key(name), set()).add(room_id)
    for alias in await db.scalars(select(SterilizationAlias)):
        if alias.cabinet_id in available:
            candidates.setdefault(alias.key, set()).add(alias.cabinet_id)
    return {key: next(iter(ids)) for key, ids in candidates.items() if key and len(ids) == 1}
