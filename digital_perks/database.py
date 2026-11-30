from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from digital_perks.config import get_settings

settings = get_settings()
engine = (
    create_async_engine(settings.async_database_url, pool_pre_ping=True, pool_size=5, max_overflow=5)
    if settings.async_database_url
    else None
)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False) if engine else None


async def get_session() -> AsyncIterator[AsyncSession]:
    if SessionLocal is None:
        raise RuntimeError("DATABASE_URL is required to use shop data")
    async with SessionLocal() as session:
        yield session


async def session_context() -> AsyncIterator[AsyncSession]:
    if SessionLocal is None:
        raise RuntimeError("DATABASE_URL is required to use shop data")
    async with SessionLocal() as session:
        yield session
