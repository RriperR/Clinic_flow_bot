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
    mapping = {}
    for room_id, name in (await rooms(db)).items():
        mapping[name_key(name)] = room_id
    for alias in await db.scalars(select(SterilizationAlias)):
        if alias.cabinet_id in mapping.values():
            mapping[alias.key] = alias.cabinet_id
    return mapping
