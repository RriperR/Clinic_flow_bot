from sqlalchemy import delete, select, text

from app.config import BotSettings
from app.infrastructure.db.access import admin_filter
from app.infrastructure.db.models import (
    AdminUser,
    AuditEvent,
    Branch,
    Cabinet,
    CabinetAlias,
    Instrument,
    InstrumentMove,
    Shift,
    SterilizationAlias,
    SterilizationRoom,
    Worker,
)
from app.infrastructure.db.sterilization import rooms as sterile_rooms
from app.infrastructure.db.store import SqlStore


class SqlAdminStore(SqlStore):
    def fixed_admins(self):
        return set(BotSettings().admin_chat_ids)

    async def legacy_admins(self):
        return await self.session.scalars(select(AdminUser.chat_id).where(AdminUser.worker_id.is_(None)))

    async def holders(self):
        return await self.session.scalars(select(AdminUser.worker_id))

    async def workers(self):
        return await self.session.scalars(select(Worker).where(Worker.active_employee).order_by(Worker.full_name))

    async def rooms(self):
        return await self.session.scalars(select(Cabinet).order_by(Cabinet.name))

    async def items(self):
        return await self.session.scalars(select(Instrument).order_by(Instrument.name))

    async def aliases(self):
        return await self.session.scalars(select(SterilizationAlias).order_by(SterilizationAlias.key))

    async def branches(self):
        return await self.session.scalars(select(Branch).order_by(Branch.id))

    async def lock_worker(self, worker_id):
        return await self.session.get(Worker, worker_id, with_for_update=True)

    async def admin(self, worker):
        return await self.session.scalar(select(AdminUser).where(admin_filter(worker)))

    async def branch(self, branch_id):
        return await self.session.get(Branch, branch_id)

    async def room_names(self, exclude):
        return await self.session.scalars(select(Cabinet.name).where(Cabinet.id != exclude))

    async def sterile(self):
        return await sterile_rooms(self.session, active=False)

    async def room(self, room_id, lock=False):
        return await self.session.get(Cabinet, room_id, with_for_update=lock or None)

    async def has_instruments(self, room_id):
        return await self.session.scalar(select(Instrument.id).where(Instrument.cabinet_id == room_id).limit(1))

    def grant(self, worker_id, chat_id, added_at):
        self.session.add(AdminUser(worker_id=worker_id, chat_id=chat_id, added_at=added_at))

    async def lock_sterile(self):
        if self.session.get_bind().dialect.name == "postgresql":
            await self.session.execute(text("SELECT pg_advisory_xact_lock(4819021)"))
        return await sterile_rooms(self.session, active=False, lock=True)

    async def new_sterile(self, name, branch_id):
        cabinet = Cabinet(name=name, is_active=True, branch_id=branch_id)
        self.session.add(cabinet)
        await self.session.flush()
        self.session.add(SterilizationRoom(cabinet_id=cabinet.id))
        await self.session.flush()
        return cabinet

    async def clear_aliases(self, room_id):
        await self.session.execute(delete(SterilizationAlias).where(SterilizationAlias.cabinet_id == room_id))

    def add_aliases(self, room_id, labels):
        self.session.add_all(SterilizationAlias(key=k, label=v, cabinet_id=room_id) for k, v in labels.items())

    def new_entry(self, room):
        return (Cabinet if room else Instrument)(is_active=True)

    async def lock_entry(self, room, entry_id):
        return await self.session.get(Cabinet if room else Instrument, entry_id, with_for_update=True)

    async def room_alias(self, room_id):
        return await self.session.scalar(select(CabinetAlias.key).where(CabinetAlias.cabinet_id == room_id).limit(1))

    async def room_shift(self, room_id, since=None):
        stmt = select(Shift.id).where(Shift.cabinet_id == room_id)
        if since is not None:
            stmt = stmt.where(Shift.date >= since)
        return await self.session.scalar(stmt.limit(1))

    async def peers(self, room, obj):
        model = Cabinet if room else Instrument
        query = select(model).where(model.id != obj.id)
        if room:
            query = query.where(Cabinet.branch_id == obj.branch_id)
        if not room:
            query = query.where(Instrument.cabinet_id == obj.cabinet_id)
        return await self.session.scalars(query)

    def add_entry(self, obj):
        self.session.add(obj)

    async def has_moves(self, room, entry_id):
        history = (
            (InstrumentMove.from_cabinet_id == entry_id) | (InstrumentMove.to_cabinet_id == entry_id)
            if room
            else InstrumentMove.instrument_id == entry_id
        )
        return await self.session.scalar(select(InstrumentMove.id).where(history).limit(1))

    async def awaiting_return(self, room_id):
        latest = (
            select(InstrumentMove.from_cabinet_id)
            .where(InstrumentMove.instrument_id == Instrument.id)
            .order_by(InstrumentMove.id.desc())
            .limit(1)
            .scalar_subquery()
        )
        return await self.session.scalar(select(Instrument.id).where(latest == room_id).limit(1))

    async def events(self, before, limit):
        query = select(AuditEvent).order_by(AuditEvent.id.desc()).limit(limit)
        if before is not None:
            query = query.where(AuditEvent.id < before)
        events = list(await self.session.scalars(query))
        return events

    async def names(self, actors):
        return dict(
            (await self.session.execute(select(Worker.id, Worker.full_name).where(Worker.id.in_(actors)))).all()
        )
