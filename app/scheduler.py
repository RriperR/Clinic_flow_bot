"""One standalone scheduler per clinic database. No Telegram connection required."""

import argparse
import asyncio
import logging
import os
import signal
from datetime import datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.combining import OrTrigger
from apscheduler.triggers.cron import CronTrigger

from app.application.admin.sync_use_case import AdminSyncService, parse_schedule
from app.config import SheetsSettings
from app.domain.shifts.value_objects import SHIFT_HOURS
from app.infrastructure.db.models import async_session
from app.infrastructure.db.repositories import (
    SqlAlchemyAnswerRepository,
    SqlAlchemyPairRepository,
    SqlAlchemyShiftRepository,
    SqlAlchemySurveyRepository,
    SqlAlchemyWorkerRepository,
)
from app.infrastructure.db.review_assignments import auto_assign
from app.infrastructure.sheets.gateway import SheetsGateway

log = logging.getLogger(__name__)


async def issue_feedback():
    ids = {
        kind: int(value) for kind in ("doctor", "assistant") if (value := os.getenv(f"FEEDBACK_FOR_{kind.upper()}_ID"))
    }
    async with async_session.begin() as db:
        count, skipped = await auto_assign(db, datetime.now(), ids)
    log.info("Feedback assignments: %s, skipped shifts: %s", count, skipped)


def create_scheduler(settings, sync):
    scheduler = AsyncIOScheduler(timezone="Europe/Moscow", job_defaults={"misfire_grace_time": 600})
    shift_ends = OrTrigger(
        [
            CronTrigger(hour=hours.end.hour, minute=hours.end.minute, timezone=scheduler.timezone)
            for hours in SHIFT_HOURS.values()
        ]
    )
    scheduler.add_job(issue_feedback, shift_ends, id="feedback")
    if settings.main_table:
        scheduler.add_job(sync.export_shifts, "cron", id="export_shifts", hour=4, minute=0)
        scheduler.add_job(sync.export_workers, "cron", id="export_workers", hour=5, minute=55)
    if settings.schedule_table or settings.main_table:
        scheduler.add_job(sync.sync_shifts, "cron", id="sync_shifts", hour=6, minute=0)
    return scheduler


def check_schedule(gateway):
    if not gateway.settings.schedule_table:
        raise SystemExit("Укажите GOOGLE_SCHEDULE_SPREADSHEET_ID")
    skipped = []
    rows = parse_schedule(gateway.read_shifts(), skipped)
    dates = {row.date for row in rows}
    print(f"Смен: {len(rows)}, пропущено: {len(skipped)}, дат: {len(dates)}, период: {min(dates)} — {max(dates)}")


async def run():
    settings = SheetsSettings()
    gateway = SheetsGateway(settings)
    sync = AdminSyncService(
        gateway,
        SqlAlchemyWorkerRepository(),
        SqlAlchemyPairRepository(),
        SqlAlchemySurveyRepository(),
        SqlAlchemyAnswerRepository(),
        SqlAlchemyShiftRepository(),
    )
    scheduler = create_scheduler(settings, sync)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    scheduler.add_job(issue_feedback, "date", id="feedback_catchup")
    scheduler.start()
    log.info("Jobs (Europe/Moscow): %s", [j.id for j in scheduler.get_jobs()] or "Sheets disabled")
    try:
        await stop.wait()
    finally:
        scheduler.shutdown(wait=False)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-schedule", action="store_true")
    if parser.parse_args().check_schedule:
        check_schedule(SheetsGateway(SheetsSettings()))
    else:
        asyncio.run(run())
