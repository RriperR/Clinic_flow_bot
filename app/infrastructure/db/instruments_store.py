from sqlalchemy import func, select

from app.infrastructure.db.models import Cabinet, Instrument, InstrumentMove, MovePhotos
from app.infrastructure.db.sterilization import rooms
from app.infrastructure.db.store import SqlStore


class SqlInstrumentsStore(SqlStore):
    async def inventory(self):
        cabinets = {c.id: c for c in await self.session.scalars(select(Cabinet))}
        instruments = {i.id: i for i in await self.session.scalars(select(Instrument).order_by(Instrument.name))}
        sterilization = await rooms(self.session)
        last_moves = {}
        if sterilization:
            # Use the same session even when many instruments are awaiting return.
            latest = select(func.max(InstrumentMove.id)).group_by(InstrumentMove.instrument_id)
            rows = await self.session.scalars(select(InstrumentMove).where(InstrumentMove.id.in_(latest)))
            last_moves = {move.instrument_id: move for move in rows}
        rows = await self.session.execute(
            select(InstrumentMove, MovePhotos.move_id)
            .outerjoin(MovePhotos)
            .order_by(InstrumentMove.id.desc())
            .limit(10)
        )
        return cabinets, instruments, sterilization, last_moves, rows

    async def photo(self, move_id, side):
        column = MovePhotos.before_key if side == "before" else MovePhotos.after_key
        key = await self.session.scalar(select(column).where(MovePhotos.move_id == move_id))
        return key
