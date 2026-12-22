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
    cabinet_id: int | None = None
    branch_id: int = 1

    @property
    def sterilization(self) -> bool:
        return (self.speciality or "").strip().casefold() == "стерилизация" or (
            self.doctor_name.strip().casefold() == "стерилизационная"
        )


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


@dataclass(frozen=True)
class ShiftHours:
    start: time
    end: time


SHIFT_HOURS = {
    ShiftType.MORNING: ShiftHours(time(7, 30), time(14)),
    ShiftType.EVENING: ShiftHours(time(14), time(21)),
}


def active_slot(at: time) -> ShiftType | None:
    return next((slot for slot, hours in SHIFT_HOURS.items() if hours.start <= at < hours.end), None)


def future_slot(day: date, slot: str, now: datetime) -> bool:
    hours = SHIFT_HOURS.get(slot)
    return hours is not None and datetime.combine(day, hours.start) > now


def finished_slot(day: date, slot: str | None, now: datetime) -> bool:
    hours = SHIFT_HOURS.get(slot)
    return hours is not None and datetime.combine(day, hours.end) <= now
