from pydantic import BaseModel, Field

from app.domain.workers.roles import Position


class Job(BaseModel):
    id: int | None = None
    role: Position
    speciality: str = Field(default="", max_length=255)
    alias: str = Field(default="", max_length=80)
