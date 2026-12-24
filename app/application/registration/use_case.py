from app.application.registration.phone import normalize_phone
from app.domain.entities import Worker
from app.domain.repositories import WorkerRepository


class RegistrationService:
    def __init__(self, workers: WorkerRepository):
        self.workers = workers

    async def list_unregistered(self) -> list[Worker]:
        return list(await self.workers.list_unregistered())

    async def register_phone(self, telegram_id: int, number: str) -> bool:
        phone = normalize_phone(number)
        if not phone:
            return False
        chat_id = str(telegram_id)
        worker_id = await self.workers.bind_phone(phone, chat_id)
        return worker_id is not None

    async def set_worker_photo(self, worker_id: int, file_id: str) -> None:
        await self.workers.set_file_id(worker_id, file_id)

    async def get_by_chat_id(self, chat_id: int, include_inactive: bool = False) -> Worker | None:
        return await self.workers.get_by_chat_id(chat_id, include_inactive=include_inactive)

    async def get_by_id(self, worker_id: int) -> Worker | None:
        return await self.workers.get_by_id(worker_id)
