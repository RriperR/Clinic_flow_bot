"""Operational checks shared by HTTP, the scheduler, and container probes."""

import asyncio
import time

from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError

from app.infrastructure.db.models import (
    async_session,
    JobState,
    LoginCode,
    LoginLimit,
    OutgoingCall,
    PasskeyChallenge,
    WebSession,
)


async def purge_expired():
    now = int(time.time())
    async with async_session.begin() as db:
        await db.execute(delete(WebSession).where(WebSession.expires <= now))
        await db.execute(delete(OutgoingCall).where(OutgoingCall.issued <= now - 300))
        await db.execute(delete(LoginCode).where(LoginCode.issued <= now - 300))
        await db.execute(delete(PasskeyChallenge).where(PasskeyChallenge.expires <= now))
        await db.execute(delete(LoginLimit).where(LoginLimit.window < now // 60 - 1440))


async def mark(job, ok):
    async with async_session.begin() as db:
        await db.merge(JobState(job=job, updated=int(time.time()), ok=ok))


async def heartbeat():
    await mark("heartbeat", True)


async def monitored(name, task):
    try:
        await task()
    except Exception:
        await mark(name, False)
        raise
    await mark(name, True)


async def health_status():
    try:
        async with asyncio.timeout(3), async_session() as db:
            states = {s.job: s for s in await db.scalars(select(JobState))}
    except (TimeoutError, SQLAlchemyError, OSError):
        return {"status": "error", "database": "error", "scheduler": "unknown"}
    beat = states.get("heartbeat")
    alive = beat is not None and 0 <= time.time() - beat.updated < 120
    failed = sorted(s.job for s in states.values() if not s.ok)
    return {
        "status": "ok" if alive and not failed else "error",
        "database": "ok",
        "scheduler": "ok" if alive else "stale",
        "failed": failed,
    }


if __name__ == "__main__":
    raise SystemExit(0 if asyncio.run(health_status())["scheduler"] == "ok" else 1)
