import pytest
from app.infrastructure.db.models import Base, Worker
from app.infrastructure.db.positions import Job, roster
from app.staff import replace_roles
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


@pytest.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine)() as db:
        db.add_all(Worker(id=i, full_name="Тёзка") for i in range(1, 5))
        await replace_roles(db, 1, {"doctor"}, [Job(role="doctor", speciality=s, alias=s) for s in ("А", "Б")])
        for i in (2, 3):
            await replace_roles(db, i, {"assistant"}, [Job(role="assistant", alias=str(i))])
        await db.commit()
        yield db
    await engine.dispose()


async def test_positions(db):
    assert len(await roster(db)) == 4
    with pytest.raises(HTTPException):
        await replace_roles(db, 4, {"doctor"}, [Job(role="doctor", alias=" а ")])
