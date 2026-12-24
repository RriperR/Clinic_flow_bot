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
from app.application.feedback import auto_assign
from app.config import SheetsSettings
from app.domain.shifts.value_objects import SHIFT_HOURS
from app.infrastructure.db.feedback_store import SqlFeedbackStore
from app.infrastructure.db.models import async_session
from app.infrastructure.db.repositories import (
    SqlAlchemyPairRepository,
    SqlAlchemyShiftRepository,
    SqlAlchemySurveyRepository,
    SqlAlchemyWorkerRepository,
)
from app.infrastructure.sheets.gateway import SheetsGateway
from app.logger import setup_logger
from app.operations import heartbeat, monitored, purge_expired

log = logging.getLogger(__name__)


async def issue_feedback():
    ids = {
        kind: int(value) for kind in ("doctor", "assistant") if (value := os.getenv(f"FEEDBACK_FOR_{kind.upper()}_ID"))
    }
    async with async_session.begin() as db:
        count, skipped = await auto_assign(SqlFeedbackStore(db), datetime.now(), ids)
    log.info("Feedback assignments: %s, skipped shifts: %s", count, skipped)


def create_scheduler(settings, sync):
    scheduler = AsyncIOScheduler(timezone="Europe/Moscow", job_defaults={"misfire_grace_time": 600})
    shift_ends = OrTrigger(
        [
            CronTrigger(hour=hours.end.hour, minute=hours.end.minute, timezone=scheduler.timezone)
            for hours in SHIFT_HOURS.values()
        ]
    )
    scheduler.add_job(monitored, shift_ends, args=("feedback", issue_feedback), id="feedback")
    if settings.main_table:
        scheduler.add_job(
            monitored, "cron", args=("export_shifts", sync.export_shifts), id="export_shifts", hour=4, minute=0
        )
        scheduler.add_job(
            monitored, "cron", args=("export_workers", sync.export_workers), id="export_workers", hour=5, minute=55
        )
    if settings.schedule_table or settings.main_table:
        scheduler.add_job(monitored, "cron", args=("sync_shifts", sync.sync_shifts), id="sync_shifts", hour=6, minute=0)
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
        SqlAlchemyShiftRepository(),
    )
    scheduler = create_scheduler(settings, sync)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    scheduler.add_job(monitored, "date", args=("feedback", issue_feedback), id="feedback_catchup")
    scheduler.add_job(heartbeat, "interval", seconds=30, next_run_time=datetime.now(), id="heartbeat")
    scheduler.add_job(
        monitored, "interval", hours=1, next_run_time=datetime.now(), args=("cleanup", purge_expired), id="cleanup"
    )
    scheduler.start()
    log.info("Jobs (Europe/Moscow): %s", [j.id for j in scheduler.get_jobs()] or "Sheets disabled")
    try:
        await stop.wait()
    finally:
        scheduler.shutdown(wait=False)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    setup_logger("bot", "bot.log")
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-schedule", action="store_true")
    if parser.parse_args().check_schedule:
        check_schedule(SheetsGateway(SheetsSettings()))
    else:
        asyncio.run(run())
