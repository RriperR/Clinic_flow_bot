from dataclasses import dataclass


@dataclass(kw_only=True)
class Worker:
    id: int | None = None
    full_name: str
    file_id: str | None = None
    chat_id: str | None = None
    speciality: str | None = None
    phone: str | None = None
    is_active: bool = True
