import asyncio
from datetime import date, datetime, timedelta

from app.application.admin.ports import AdminSyncGateway
from app.application.knowledge_base.use_case import KnowledgeBaseService
from app.domain.entities import Pair, Survey
from app.domain.repositories import (
    AnswerRepository,
    PairRepository,
    ShiftRepository,
    SurveyRepository,
    WorkerRepository,
)
from app.domain.shifts.value_objects import format_shift_date, parse_shift_date, ShiftImportRow
from app.logger import setup_logger

logger = setup_logger("bot", "bot.log")


def parse_schedule(rows: list[list[str]], skipped: list[date | None] | None = None) -> list[ShiftImportRow]:
    if skipped is None:
        skipped = []
    schedule: list[ShiftImportRow] = []
    for row in rows:
        fields = [cell.strip() for cell in row[1:7]]
        if not any(fields):
            continue
        code, day, doctor, planned, speciality, cabinet = (fields + [""] * 6)[:6]
        slot = {"1": "morning", "2": "evening"}.get(code)
        try:
            shift_date = parse_shift_date(day)
        except ValueError:
            skipped.append(None)
            continue
        aliases = [cell.strip().casefold() for cell in row[7:9]]
        missing_alias = aliases and (
            aliases[0] in ("", "n") or (planned.strip("-") and (len(aliases) < 2 or aliases[1] in ("", "n")))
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
                doctor_alias=row[7].strip() if len(row) > 7 else None,
                assistant_alias=row[8].strip() if len(row) > 8 and row[8].strip().casefold() != "n" else None,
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
        answers: AnswerRepository,
        shifts: ShiftRepository,
        knowledge_base: KnowledgeBaseService | None = None,
    ):
        self.gateway = gateway
        self.workers = workers
        self.pairs = pairs
        self.surveys = surveys
        self.answers = answers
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

    async def sync_surveys(self) -> int:
        self._log_job_event("sync_surveys", "start")
        try:
            rows = self.gateway.read_surveys()
            await self.surveys.clear_all()
            created = 0
            for row in rows:
                id_value = row[0].strip() if row else ""
                if not id_value.isdigit() or len(row) < 12 or row[1].strip().startswith("PWA · "):
                    continue
                survey = Survey(
                    id=int(id_value),
                    speciality=row[1].strip(),
                    question1=row[2].strip(),
                    question1_type=row[3].strip(),
                    question2=row[4].strip(),
                    question2_type=row[5].strip(),
                    question3=row[6].strip(),
                    question3_type=row[7].strip(),
                    question4=row[8].strip(),
                    question4_type=row[9].strip(),
                    question5=row[10].strip(),
                    question5_type=row[11].strip(),
                )
                await self.surveys.add(survey)
                created += 1
            self._log_job_event("sync_surveys", "ok", f"new={created}")
            return created
        except Exception as exc:
            self._log_job_event("sync_surveys", "error", f"{type(exc).__name__}: {exc}")
            raise

    async def sync_shifts(self) -> int:
        self._log_job_event("sync_shifts", "start")
        try:
            rows = await asyncio.to_thread(self.gateway.read_shifts)
            skipped: list[date | None] = []
            schedule = parse_schedule(rows, skipped)
            if skipped:
                logger.warning("Skipped invalid schedule rows: %d", len(skipped))
            count = await self.shifts.sync_schedule(schedule, protected_dates=set(skipped))
            self._log_job_event("sync_shifts", "ok", f"rows={count}")
            return count
        except Exception as exc:
            self._log_job_event("sync_shifts", "error", f"{type(exc).__name__}: {exc}")
            raise

    async def sync_all(self) -> None:
        await self.sync_pairs()
        # await self.sync_surveys()
        await self.sync_shifts()

    async def export_answers(self) -> None:
        self._log_job_event("export_answers", "start")
        try:
            answers = await self.answers.list_all()
            headers = [
                "object",
                "subject",
                "survey",
                "survey_date",
                "completed_at",
                "question1",
                "answer1",
                "question2",
                "answer2",
                "question3",
                "answer3",
                "question4",
                "answer4",
                "question5",
                "answer5",
            ]

            def serialize():
                for ans in answers:
                    row = [getattr(ans, f, "") for f in headers]
                    yield ["" if cell is None else str(cell) for cell in row]

            self.gateway.export_answers(headers, serialize())
            self._log_job_event("export_answers", "ok", f"rows={len(answers)}")
        except Exception as exc:
            self._log_job_event("export_answers", "error", f"{type(exc).__name__}: {exc}")
            raise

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
