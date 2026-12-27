"""One session per request. Serialize both clients even when a slot is empty."""

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.domain.shifts.booking import ConflictError, Doctor, NewPlace, Place, Room, Schedule
from app.domain.workers.roles import Position
from app.infrastructure.db.audit import record
from app.infrastructure.db.models import Branch, Cabinet, Shift, ShiftPlan, SterilizationRoom
from app.infrastructure.db.positions import roster


class SqlBookingStore:
    def __init__(self, db, source="web"):
        self.db = db
        self.source = source
        self.rows = {}

    async def load(self, day, slot, *, lock):
        db = self.db
        cabinets = select(Cabinet).order_by(Cabinet.id)
        shifts = select(Shift).where(Shift.date == day, Shift.type == slot).order_by(Shift.id)
        if lock:
            if db.get_bind().dialect.name == "postgresql":
                # Separate advisory namespace from staff phone locks. Never lock unrelated cabinets.
                await db.execute(
                    text("SELECT pg_advisory_xact_lock(17421, hashtext(:slot))"), {"slot": f"{day}:{slot}"}
                )
            shifts = shifts.with_for_update().execution_options(populate_existing=True)
        rooms = {c.id: c for c in await db.scalars(cabinets) if c.is_active}
        sterile = set(await db.scalars(select(SterilizationRoom.cabinet_id)))
        self.rows = {r.id: r for r in await db.scalars(shifts)}
        return Schedule(
            places=[
                Place(
                    id=r.id,
                    assistant_id=r.assistant_id,
                    doctor_id=r.doctor_id,
                    planned_id=r.planned_id,
                    manual=bool(r.manual),
                    assistant_required=r.assistant_required,
                    has_plan=r.plan is not None,
                    position_id=r.plan.doctor_position if r.plan else None,
                    branch_id=r.branch_id,
                    cabinet_id=r.cabinet_id,
                    chair_no=r.chair_no,
                    doctor_name=r.doctor_name,
                    speciality=r.speciality,
                    cabinet=r.cabinet,
                    room_label=r.room_label,
                    room_active=r.cabinet_id in rooms,
                )
                for r in self.rows.values()
            ],
            branches=dict((await db.execute(select(Branch.id, Branch.name).order_by(Branch.id))).all()),
            rooms={i: Room(c.name, c.branch_id) for i, c in rooms.items() if i in sterile},
            doctors={
                a.id: Doctor(w.id, w.full_name, a.speciality, alias.label if alias else None, w.avatar_key)
                for a, alias, w in await roster(db)
                if a.role == Position.DOCTOR and w.is_active
            },
        )

    def new_row(self, data, decision):
        shared = self.rows.get(decision.shared_id)
        row = Shift(
            session_id=shared.session_id if shared else None,
            legacy_doctor_id=shared.doctor_id if shared else None,
            branch_id=decision.branch_id,
            date=data.day,
            type=data.slot,
            doctor_name=decision.name,
            speciality=decision.speciality,
            manual=data.action == "manual",
            cabinet_id=shared.cabinet_id if shared else decision.cabinet_id,
            cabinet=decision.name
            if decision.cabinet_id
            else (shared.cabinet if shared and not shared.chair_no else None),
            plan=ShiftPlan(doctor_position=data.position_id) if data.position_id is not None else None,
        )
        self.db.add(row)
        return row

    async def save(self, actor, data, decision):
        db = self.db
        row = self.new_row(data, decision) if isinstance(decision, NewPlace) else self.rows[decision.id]
        details = {}
        action = data.action
        try:
            if action in {"take", "manual"}:
                row.assistant_id, row.assistant_name = actor.id, actor.name
                action = "signup"
                details["manual"] = bool(row.manual)
            elif action == "cancel":
                if decision.delete:
                    await db.delete(row)
                else:
                    row.assistant_id = row.assistant_name = None
            else:
                details.update(day=str(data.day), slot=data.slot)
                if action == "delete":
                    details["assistant"] = row.assistant_id
                    await db.delete(row)
                else:
                    details.update(position=data.position_id, cabinet=row.cabinet_id)
            await db.flush()
            record(db, actor.id, f"shift.{action}", row.id, source=self.source, **details)
            await db.commit()
        except IntegrityError as exc:
            await db.rollback()
            raise ConflictError from exc
