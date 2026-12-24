"""Run under the nightly backup lock. Do not remove the movements themselves."""

import asyncio
from datetime import datetime, UTC

from app import attachments
from app.application import retention
from app.infrastructure.db.models import async_session
from app.infrastructure.db.retention_store import SqlRetentionStore


async def expire(now):
    await retention.expire(SqlRetentionStore(async_session), now)


async def drain():
    await retention.drain(SqlRetentionStore(async_session), attachments.storage)


async def run():
    await expire(datetime.now(UTC))
    await drain()


if __name__ == "__main__":
    asyncio.run(run())
