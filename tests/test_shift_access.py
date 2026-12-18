from datetime import datetime
from unittest.mock import AsyncMock

import pytest
from app.application.shifts import admin_use_case
from app.domain.shifts.entities import Shift
from app.domain.shifts.value_objects import ShiftType


@pytest.mark.asyncio
async def test_admin_cannot_change_closed_or_future_shift(monkeypatch):
    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 17, 14, 0)

    monkeypatch.setattr(admin_use_case, "datetime", FixedClock)
    shifts = AsyncMock()
    service = admin_use_case.ShiftAdminService(AsyncMock(), shifts)
    shift = Shift(id=12, date=FixedClock.now().date(), type=ShiftType.MORNING, doctor_name="А", assistant_id=None)
    shifts.get_by_id.return_value = shift
    assert not await service.delete_shift_today(12)
    assert not await service.create_shift_today("А", "morning")
    shifts.delete_by_id.assert_not_awaited()
    shifts.add_slot.assert_not_awaited()
    shift.type = ShiftType.EVENING
    shifts.delete_by_id.return_value = True
    assert await service.delete_shift_today(12)


@pytest.mark.asyncio
async def test_head_nurse_can_join_as_assistant():
    from app.application.shifts.use_case import ShiftService

    workers = AsyncMock()
    workers.has_position.side_effect = lambda worker_id, role: role == "head_nurse"
    service = ShiftService(workers, AsyncMock(), AsyncMock())
    assert await service.get_assistant(123) is workers.get_by_chat_id.return_value
