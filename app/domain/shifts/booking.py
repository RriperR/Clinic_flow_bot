"""Decisions about a single active shift. No persistence or client dependencies."""

from dataclasses import dataclass
from datetime import date
from typing import Literal

from app.domain.workers.roles import MAIN_BRANCH
from app.text_utils import name_key


class BookingError(Exception):
    pass


class ForbiddenError(BookingError):
    pass


class InvalidSelectionError(BookingError):
    pass


class ConfirmationRequiredError(BookingError):
    pass


class ConflictError(BookingError):
    pass


@dataclass(kw_only=True)
class Selection:
    day: date
    slot: str
    action: Literal["take", "cancel", "manual", "create", "delete"]
    target: int | Literal["sterilization"]
    position_id: int | None = None
    cabinet_id: int | None = None
    branch_id: int | None = None
    extra_confirmed: bool = False


@dataclass(frozen=True)
class Actor:
    id: int
    name: str
    assistant: bool
    manager: bool = False


@dataclass(frozen=True)
class Doctor:
    id: int
    name: str
    speciality: str
    alias: str | None
    avatar: str | None


@dataclass(frozen=True)
class Room:
    name: str
    branch_id: int


@dataclass(frozen=True, kw_only=True)
class Place:
    id: int
    assistant_id: int | None
    doctor_id: int | None
    position_id: int | None
    planned_id: int | None
    branch_id: int | None
    cabinet_id: int | None
    chair_no: int | None
    doctor_name: str | None
    speciality: str | None
    cabinet: str | None
    room_label: str | None
    room_active: bool
    has_plan: bool
    assistant_required: bool | None = None
    manual: bool = False


@dataclass(frozen=True)
class Schedule:
    places: list[Place]
    branches: dict[int, str]
    rooms: dict[int, Room]
    doctors: dict[int, Doctor]

    def current(self, actor):
        return next((r for r in self.places if r.assistant_id == actor.id), None)

    def available(self, actor, row):
        return (
            row.assistant_id is None
            and row.doctor_id != actor.id
            and (not row.chair_no or row.room_active)
            and (row.cabinet_id in self.rooms or name_key(row.doctor_name) != "стерилизационная")
        )


@dataclass(frozen=True, kw_only=True)
class NewPlace:
    branch_id: int
    name: str
    speciality: str
    cabinet_id: int | None = None
    shared_id: int | None = None


def require_confirmation(data, matches, message):
    if not data.extra_confirmed and any(r.assistant_id is not None for r in matches):
        raise ConfirmationRequiredError(message)


def choose(schedule: Schedule, actor: Actor, data: Selection) -> NewPlace | Place:
    manual = data.action == "manual"
    sterile = data.target == "sterilization"
    if data.position_id != (None if sterile else data.target) or (not sterile and data.cabinet_id is not None):
        raise InvalidSelectionError
    if sterile:
        cabinet_id = data.cabinet_id
        if cabinet_id is None and len(schedule.rooms) == 1:
            cabinet_id = next(iter(schedule.rooms))
        room = schedule.rooms.get(cabinet_id)
        if not room:
            raise ConflictError("Выберите действующую стерилизационную")
        branch = room.branch_id
        name, speciality = room.name, "Стерилизация"
    else:
        branch = data.branch_id
        if branch is None and len(schedule.branches) <= 1:
            branch = next(iter(schedule.branches), MAIN_BRANCH)
        if branch is None or (schedule.branches and branch not in schedule.branches):
            raise ConflictError("Выберите филиал")
        doctor = schedule.doctors.get(data.target)
        if not doctor:
            raise ConflictError
        if manual and doctor.id == actor.id:
            raise InvalidSelectionError
        name, speciality = doctor.name, doctor.speciality
    rows = [r for r in schedule.places if r.branch_id == branch]
    if sterile:
        matches = [r for r in rows if r.cabinet_id == cabinet_id]
        if manual:
            require_confirmation(data, matches, "В эту стерилизационную уже записались")
    else:
        matches = [r for r in rows if r.position_id == data.target or (not r.has_plan and r.doctor_id == doctor.id)]
        if manual and len({r.cabinet_id for r in matches}) > 1:
            raise ConflictError("Выберите нужный кабинет в расписании")
        if matches and not manual:
            raise ConflictError
        require_confirmation(data, (r for r in matches if r.chair_no), "У этого врача уже есть ассистент")
    free = [r for r in matches if r.assistant_id is None]
    if manual and free:
        return min(free, key=lambda r: r.planned_id != actor.id)
    if manual and matches and not data.extra_confirmed:
        raise ConfirmationRequiredError("На смену уже записались")
    return NewPlace(
        branch_id=branch,
        name=name,
        speciality=speciality,
        cabinet_id=cabinet_id if sterile else None,
        shared_id=matches[0].id if manual and matches and not sterile else None,
    )


@dataclass(frozen=True)
class Removal:
    id: int
    delete: bool


def decide(schedule: Schedule, actor: Actor, data: Selection) -> NewPlace | Place | Removal:
    if data.action in {"take", "manual"} and schedule.current(actor):
        raise ConflictError
    if data.action in {"manual", "create"}:
        return choose(schedule, actor, data)
    row = next((r for r in schedule.places if r.id == data.target), None)
    if not row:
        raise ConflictError
    if data.action == "take":
        if not schedule.available(actor, row):
            raise ConflictError
        matches = [r for r in schedule.places if r.cabinet_id == row.cabinet_id]
        if row.chair_no:
            require_confirmation(
                data,
                (r for r in matches if r.doctor_id == row.doctor_id and r.doctor_id is not None),
                "У этого врача уже есть ассистент",
            )
        elif row.cabinet_id in schedule.rooms:
            require_confirmation(data, matches, "В эту стерилизационную уже записались")
        return row
    if data.action == "cancel" and row.assistant_id != actor.id:
        raise ConflictError
    return Removal(row.id, delete=data.action == "delete" or row.manual)
