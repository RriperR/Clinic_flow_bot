from dataclasses import dataclass
from datetime import date, datetime, time
from enum import StrEnum

SHIFT_DATE_FORMAT = "%d.%m.%Y"


class ShiftType(StrEnum):
    MORNING = "morning"
    EVENING = "evening"


@dataclass(frozen=True)
class ShiftImportRow:
    """Строка графика смен из внешнего источника для массовой загрузки."""

    doctor_name: str
    date: date
    type: ShiftType | str
    scheduled_assistant_name: str | None = None
    speciality: str | None = None
    cabinet: str | None = None
    doctor_alias: str | None = None
    assistant_alias: str | None = None
    doctor_position: int | None = None
    assistant_position: int | None = None

    @property
    def sterilization(self) -> bool:
        return (self.speciality or "").strip().casefold() == "стерилизация"


def format_shift_date(value: date | datetime) -> str:
    return value.strftime(SHIFT_DATE_FORMAT)


def parse_shift_date(value: date | str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.strptime(value, SHIFT_DATE_FORMAT).date()


def parse_shift_type(value: str | ShiftType) -> ShiftType:
    return value if isinstance(value, ShiftType) else ShiftType(value)


def future_slot(day: date, slot: str, now: datetime) -> bool:
    starts = {ShiftType.MORNING: time(7, 30), ShiftType.EVENING: time(14)}
    return slot in starts and datetime.combine(day, starts[slot]) > now
