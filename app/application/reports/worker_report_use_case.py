from collections.abc import Awaitable, Callable

from app.application.reports.dto import WorkerShiftReport
from app.domain.entities import Worker
from app.domain.repositories import WorkerRepository


class WorkerReportService:
    def __init__(self, workers: WorkerRepository, stats: Callable[[int], Awaitable[dict[str, int]]]):
        self.workers = workers
        self.stats = stats

    async def get_report_for_chat_id(self, chat_id: int) -> WorkerShiftReport | None:
        worker = await self.workers.get_by_chat_id(chat_id)
        if not worker:
            return None
        return await self.build_report_for_worker(worker)

    async def build_report_for_worker(self, worker: Worker) -> WorkerShiftReport:
        return WorkerShiftReport(**await self.stats(worker.id))
