from datetime import date, datetime
from typing import Protocol
from zoneinfo import ZoneInfo

from app.domain.shifts.booking import (
    Actor,
    ConflictError,
    decide,
    ForbiddenError,
    InvalidSelectionError,
    NewPlace,
    Place,
    Removal,
    Schedule,
    Selection,
)
from app.domain.shifts.value_objects import active_slot


class BookingStore(Protocol):
    async def load(self, day: date, slot: str, *, lock: bool) -> Schedule: ...
    async def save(self, actor: Actor, data: Selection, decision: Place | NewPlace | Removal) -> None: ...


class BookingService:
    def guess_shift_type_from_now(self):
        now = datetime.now(ZoneInfo("Europe/Moscow"))
        return active_slot(now.time()), now.date()

    async def options(self, store: BookingStore, actor: Actor):
        if not actor.assistant and not actor.manager:
            raise ForbiddenError
        slot, day = self.guess_shift_type_from_now()
        return day, slot, await store.load(day, slot, lock=False) if slot else None

    async def change(self, store: BookingStore, actor: Actor, data: Selection):
        if data.action not in {"manual", "create", "take", "cancel", "delete"}:
            raise InvalidSelectionError
        if data.target == "sterilization" and data.action not in {"manual", "create"}:
            raise InvalidSelectionError
        if not (actor.manager if data.action in {"create", "delete"} else actor.assistant):
            raise ForbiddenError
        if not data.slot or self.guess_shift_type_from_now() != (data.slot, data.day):
            raise ConflictError("Смена завершена или ещё не началась")
        schedule = await store.load(data.day, data.slot, lock=True)
        decision = decide(schedule, actor, data)
        if self.guess_shift_type_from_now() != (data.slot, data.day):
            raise ConflictError("Смена завершена")
        await store.save(actor, data, decision)
