from sqlalchemy import select

from app.infrastructure.db.models import Worker
from app.infrastructure.db.store import SqlStore


class SqlAvatarsStore(SqlStore):
    async def visible(self, key):
        return await self.session.scalar(select(Worker.id).where(Worker.active_employee, Worker.avatar_key == key))

    async def lock_worker(self, worker_id):
        return await self.session.scalar(
            select(Worker)
            .where(Worker.id == worker_id, Worker.active_employee)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
