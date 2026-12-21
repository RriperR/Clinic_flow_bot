from datetime import date, datetime

from app.application.shifts.use_case import detect_shift_type
from app.domain.repositories import ShiftRepository, WorkerRepository
from app.text_utils import normalize_text


class ShiftAdminService:
    def __init__(self, workers: WorkerRepository, shifts: ShiftRepository):
        self.workers = workers
        self.shifts = shifts

    @staticmethod
    def _today() -> date:
        return datetime.now().date()

    async def list_today_shifts(self):
        shifts = list(await self.shifts.list_by_date(self._today()))
        order = {"morning": 0, "evening": 1}
        shifts.sort(
            key=lambda s: (
                order.get(s.type, 2),
                normalize_text(s.doctor_name),
                s.id or 0,
            )
        )
        return shifts

    async def list_workers(self):
        return list(await self.workers.list_all())

    async def get_worker(self, worker_id: int):
        return await self.workers.get_by_id(worker_id)

    async def get_shift(self, shift_id: int):
        return await self.shifts.get_by_id(shift_id)

    async def create_shift_today(self, doctor_id: int, shift_type: str) -> bool:
        now = datetime.now()
        if shift_type != detect_shift_type(now.hour, now.minute):
            return False
        existing = [s for s in await self.list_today_shifts() if s.doctor_id == doctor_id and s.type == shift_type]
        if existing:
            return False
        doctor = await self.get_worker(doctor_id)
        return bool(doctor and await self.shifts.add_slot(doctor_id, doctor.full_name, self._today(), shift_type))

    async def delete_shift_today(self, shift_id: int) -> bool:
        shift = await self.shifts.get_by_id(shift_id)
        if not shift:
            return False
        now = datetime.now()
        if shift.date != now.date() or shift.type != detect_shift_type(now.hour, now.minute):
            return False
        return await self.shifts.delete_by_id(shift_id)
