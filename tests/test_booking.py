from datetime import date
from unittest.mock import AsyncMock

import pytest
from app.application.shifts.booking import BookingService
from app.domain.shifts.booking import (
    Actor,
    ConfirmationRequiredError,
    ConflictError,
    decide,
    ForbiddenError,
    Place,
    Room,
    Schedule,
    Selection,
)


def test_second_assistant_needs_confirmation_only_in_same_room():
    place = Place(
        id=5,
        doctor_id=None,
        position_id=None,
        assistant_id=2,
        planned_id=None,
        branch_id=1,
        cabinet_id=11,
        room_active=True,
        cabinet=None,
        room_label=None,
        doctor_name=None,
        chair_no=None,
        speciality=None,
        has_plan=False,
    )
    schedule = Schedule([place], {1: "Шамиля", 2: "Гамидова"}, {11: Room("Ст", 1), 12: Room("Ст (Г)", 2)}, {})
    actor = Actor(1, "Ассистент", True)
    data = Selection(day=date.today(), slot="morning", action="manual", target="sterilization", cabinet_id=11)
    with pytest.raises(ConfirmationRequiredError):
        decide(schedule, actor, data)
    data.cabinet_id = 12
    assert decide(schedule, actor, data).branch_id == 2
    data.cabinet_id = 11
    data.extra_confirmed = True
    assert decide(schedule, actor, data).branch_id == 1


async def test_booking_rechecks_time_after_waiting_for_lock():
    day = date.today()
    service = BookingService()
    times = iter([("morning", day), ("evening", day)])
    service.guess_shift_type_from_now = lambda: next(times)
    store = AsyncMock()
    store.load.return_value = Schedule([], {}, {11: Room("Ст", 1)}, {})
    data = Selection(day=day, slot="morning", action="manual", target="sterilization", cabinet_id=11)
    with pytest.raises(ForbiddenError):
        await service.change(store, Actor(1, "Врач", False), data)
    store.load.assert_not_awaited()
    with pytest.raises(ConflictError):
        await service.change(store, Actor(2, "Ассистент", True), data)
    store.save.assert_not_awaited()
