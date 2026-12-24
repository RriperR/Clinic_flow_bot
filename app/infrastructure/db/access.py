from sqlalchemy import select

from app.config import BotSettings
from app.domain.workers.roles import permissions
from app.infrastructure.db.models import AdminUser
from app.infrastructure.db.positions import positions


def admin_filter(worker):
    by_id = AdminUser.worker_id == worker.id
    if not worker.chat_id:
        return by_id
    return by_id | (AdminUser.worker_id.is_(None) & (AdminUser.chat_id == worker.chat_id))


async def is_admin(db, worker):
    return worker.chat_id in BotSettings().admin_chat_ids or bool(
        await db.scalar(select(AdminUser.id).where(admin_filter(worker)))
    )


async def access(db, worker):
    admin = await is_admin(db, worker)
    return permissions(await positions(db, worker.id), admin)
