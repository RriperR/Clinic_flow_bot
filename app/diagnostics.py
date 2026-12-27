"""Read-only, admin-only status. No Docker socket, chat IDs or provider responses."""
import json
import os
import time
from pathlib import Path

from sqlalchemy import select

from app.infrastructure.db.models import JobState

STATUS = Path("/run/clinic-status")


def snapshot(path, fields, now):
    try:
        data = json.loads(path.read_text())
        if not 0 <= now - data["updated"] <= 720:
            return None
        return {key: data.get(key) for key in fields if type(data.get(key)) in (int, bool)}
    except (OSError, ValueError, KeyError, TypeError):
        return None


async def diagnostics(db):
    now = int(time.time())
    jobs = {job.job: job for job in await db.scalars(select(JobState))}
    beat = jobs.get("heartbeat")
    sync = jobs.get("sync_shifts")
    return {
        "version": os.getenv("CLINIC_VERSION", "").split(":")[-1] or None,
        "scheduler": bool(beat and 0 <= now - beat.updated < 120),
        "sync": {"ok": sync.ok, "updated": sync.updated} if sync else None,
        "failed": sorted(k for k, v in jobs.items() if not v.ok),
        "host": snapshot(
            STATUS / "node.json", ("updated", "backup", "disk", "ram", "bot", "release", "backup_failed"), now
        ),
        "services": snapshot(STATUS / "services.json", ("updated", "telegram", "llm"), now),
    }
