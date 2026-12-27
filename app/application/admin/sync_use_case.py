import asyncio
import logging
from datetime import date, datetime, timedelta

from app.application.admin.ports import AdminSyncGateway, ScheduleRows
from app.application.knowledge_base.use_case import KnowledgeBaseService
from app.domain.entities import Pair
from app.domain.repositories import (
    PairRepository,
    ShiftRepository,
    SurveyRepository,
    WorkerRepository,
)
from app.domain.shifts.value_objects import format_shift_date, no_assistant_required, parse_shift_date, ShiftImportRow

logger = logging.getLogger("bot")


def parse_schedule(rows: list[list[str]], skipped: list[date | None] | None = None) -> list[ShiftImportRow]:
    if skipped is None:
        skipped = []
    schedule: list[ShiftImportRow] = []
    for row in rows:
        fields = [cell.strip() for cell in row[1:7]]
        if not any(fields):
            continue
        aliases = [cell.strip() for cell in row[7:9]]
        optional = len(fields) > 3 and no_assistant_required(fields[3])
        if optional:
            fields[3] = ""
            aliases = aliases[:1]
        code, day, doctor, planned, speciality, cabinet = (fields + [""] * 6)[:6]
        slot = {"1": "morning", "2": "evening"}.get(code)
        try:
            shift_date = parse_shift_date(day)
        except ValueError:
            skipped.append(None)
            continue
        doctor_alias = aliases[0] if aliases else None
        assistant_alias = aliases[1] if len(aliases) > 1 and aliases[1].casefold() not in ("", "n") else None
        missing_alias = aliases and (
            doctor_alias.casefold() in ("", "n") or (planned.strip("-") and not assistant_alias)
        )
        if not slot or not doctor or missing_alias or any(cell.startswith("#") for cell in fields + aliases):
            skipped.append(shift_date)
            continue
        schedule.append(
            ShiftImportRow(
                doctor_name=doctor,
                date=shift_date,
                type=slot,
                scheduled_assistant_name=None if planned == "-----------" else planned or None,
                speciality=speciality,
                cabinet=cabinet,
                doctor_alias=doctor_alias,
                assistant_alias=assistant_alias,
                assistant_required=False if optional else (True if planned.strip("-") else None),
            )
        )
    if not schedule:
        raise ValueError("Пустое расписание. Импорт пропущен")
    return schedule


class AdminSyncService:
    def __init__(
        self,
        gateway: AdminSyncGateway,
        workers: WorkerRepository,
        pairs: PairRepository,
        surveys: SurveyRepository,
        shifts: ShiftRepository,
        knowledge_base: KnowledgeBaseService | None = None,
    ):
        self.gateway = gateway
        self.workers = workers
        self.pairs = pairs
        self.surveys = surveys
        self.shifts = shifts
        self.knowledge_base = knowledge_base

    async def export_workers(self) -> None:
        workers = await self.workers.list_all(include_inactive=False)
        headers = ["ID", "ФИО", "Специальность", "Телефон", "Активен"]
        rows = [
            [str(w.id), w.full_name or "", w.speciality or "", w.phone or "", "Да" if w.is_active else "Нет"]
            for w in workers
        ]
        await asyncio.to_thread(self.gateway.export_workers, headers, rows)
        if self.gateway.positions_enabled() is True:
            columns = ["Имя графика", "ФИО", "Специальность", "Должность", "ID сотрудника", "ID позиции"]
            await asyncio.to_thread(self.gateway.export_workers, columns, await self.workers.schedule_rows())

    async def sync_pairs(self, today: date | None = None) -> int:
        self._log_job_event("sync_pairs", "start")
        try:
            if today is None:
                today = datetime.now().date()
            rows = self.gateway.read_pairs()
            created = 0
            for row in rows:
                if len(row) < 5:
                    continue
                try:
                    row_date = parse_shift_date(row[4].strip())
                except ValueError:
                    continue
                if row_date != today:
                    continue
                pair = Pair(
                    subject=row[0].strip(),
                    object=row[1].strip(),
                    survey=row[2].strip(),
                    weekday=row[3].strip(),
                    date=row_date,
                )
                if await self.pairs.add(pair):
                    created += 1
            self._log_job_event("sync_pairs", "ok", f"new={created}")
            return created
        except Exception as exc:
            self._log_job_event("sync_pairs", "error", f"{type(exc).__name__}: {exc}")
            raise

    async def sync_shifts(self) -> int:
        self._log_job_event("sync_shifts", "start")
        try:
            rows = await asyncio.to_thread(self.gateway.read_shifts)
            skipped: list[date | None] = []
            schedule = parse_schedule(rows, skipped)
            if skipped:
                logger.warning("Skipped invalid schedule rows: %d", len(skipped))
            empty_chairs = set()
            if isinstance(rows, ScheduleRows):
                for day, code, room in rows.empty_chairs:
                    slot = {"1": "morning", "2": "evening"}.get(code)
                    if slot:
                        try:
                            empty_chairs.add((parse_shift_date(day), slot, room))
                        except ValueError:
                            skipped.append(None)
            # The legacy export may be truncated before invalid rows and vacancies are filtered.
            size = rows.source_size if isinstance(rows, ScheduleRows) else len(rows)
            count = await self.shifts.sync_schedule(
                schedule, protected_dates=set(skipped), empty_chairs=empty_chairs, truncated=size == 30
            )
            self._log_job_event("sync_shifts", "ok", f"rows={count}")
            return count
        except Exception as exc:
            self._log_job_event("sync_shifts", "error", f"{type(exc).__name__}: {exc}")
            raise

    async def sync_all(self) -> None:
        await self.sync_pairs()
        await self.sync_shifts()

    async def export_shifts(self, target_date: date | None = None) -> None:
        self._log_job_event("export_shifts", "start")
        try:
            if target_date is None:
                target_date = (datetime.now() - timedelta(days=1)).date()
            shifts = await self.shifts.list_by_date(target_date)
            headers = [
                "doctor_name",
                "scheduled_assistant_name",
                "assistant_name",
                "date",
                "type",
                "speciality",
                "cabinet",
                "manual",
            ]

            def serialize():
                for shift in shifts:
                    shift_type = shift.type
                    if shift_type == "morning":
                        shift_type = "утренняя"
                    elif shift_type == "evening":
                        shift_type = "вечерняя"
                    row = [
                        shift.doctor_name,
                        shift.scheduled_assistant_name or "",
                        shift.assistant_name or "",
                        format_shift_date(shift.date),
                        shift_type,
                        shift.speciality or "",
                        shift.cabinet or "",
                        "Да" if shift.manual else "Нет",
                    ]
                    yield ["" if v is None else str(v) for v in row]

            await asyncio.to_thread(self.gateway.export_shifts, headers, serialize())
            self._log_job_event("export_shifts", "ok", f"rows={len(shifts)} date={format_shift_date(target_date)}")
        except Exception as exc:
            self._log_job_event("export_shifts", "error", f"{type(exc).__name__}: {exc}")
            raise

    def _log_job_event(self, job_name: str, status: str, details: str | None = None) -> None:
        icons = {
            "start": "🔄",
            "ok": "✅",
            "error": "❌",
        }
        icon = icons.get(status, "ℹ️")
        file_message = f"{job_name} status={status}"
        if details:
            file_message += f" {details}"
        telegram_lines = [
            f"{icon} {job_name}",
            f"статус: {status}",
        ]
        if details:
            telegram_lines.append(details)
        logger.info(
            file_message,
            extra={
                "send_to_telegram": True,
                "telegram_message": "\n".join(telegram_lines),
            },
        )
