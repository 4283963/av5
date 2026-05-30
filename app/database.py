from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator, Callable, Optional, TypeVar

from loguru import logger
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.config import get_settings

R = TypeVar("R")


class Base(DeclarativeBase):
    pass


class DatabaseManager:
    def __init__(self) -> None:
        self._sync_engine: Optional[Engine] = None
        self._async_engine: Optional[AsyncEngine] = None
        self._sync_session_factory: Optional[sessionmaker[Session]] = None
        self._async_session_factory: Optional[async_sessionmaker[AsyncSession]] = None
        self._initialized = False
        self.initialize()

    def initialize(self) -> None:
        """Initialize or re-initialize database engines with current settings."""
        if self._initialized:
            self.dispose()
        self._initialize_engines()
        self._initialized = True

    def _initialize_engines(self) -> None:
        db_config = get_settings().db
        poolclass = NullPool if get_settings().is_testing else None

        sync_url = db_config.url
        if "sqlite+aiosqlite" in sync_url:
            async_url = sync_url
            sync_url = sync_url.replace("sqlite+aiosqlite", "sqlite")
        else:
            async_url = sync_url.replace("mysql+pymysql", "mysql+aiomysql")

        common_kwargs: dict[str, Any] = {
            "poolclass": poolclass,
            "echo": get_settings().is_development,
        }

        is_sqlite = "sqlite" in sync_url

        if poolclass is None and not is_sqlite:
            common_kwargs.update({
                "pool_pre_ping": True,
                "pool_recycle": 3600,
                "pool_size": db_config.pool_size,
                "max_overflow": db_config.max_overflow,
            })

        self._sync_engine = create_engine(sync_url, **common_kwargs)
        self._async_engine = create_async_engine(async_url, **common_kwargs)

        self._sync_session_factory = sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=self._sync_engine,
            expire_on_commit=False,
        )

        self._async_session_factory = async_sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=self._async_engine,
            expire_on_commit=False,
            class_=AsyncSession,
        )

        logger.info("Database engines initialized successfully")

    @property
    def sync_engine(self) -> Engine:
        assert self._sync_engine is not None, "Database not initialized"
        return self._sync_engine

    @property
    def async_engine(self) -> AsyncEngine:
        assert self._async_engine is not None, "Database not initialized"
        return self._async_engine

    def sync_session(self) -> Session:
        assert self._sync_session_factory is not None, "Database not initialized"
        return self._sync_session_factory()

    def async_session(self) -> AsyncSession:
        assert self._async_session_factory is not None, "Database not initialized"
        return self._async_session_factory()

    @asynccontextmanager
    async def async_session_scope(self) -> AsyncGenerator[AsyncSession, None]:
        session = self.async_session()
        try:
            yield session
            await session.commit()
        except Exception as e:
            await session.rollback()
            logger.error(f"Database session error, rolling back: {str(e)}")
            raise
        finally:
            await session.close()

    def recreate_tables(self) -> None:
        Base.metadata.drop_all(self.sync_engine)
        Base.metadata.create_all(self.sync_engine)
        logger.info("Database tables recreated")

    def create_tables(self) -> None:
        Base.metadata.create_all(self.sync_engine)
        logger.info("Database tables created")

    def dispose(self) -> None:
        if self._sync_engine:
            self._sync_engine.dispose()
        if self._async_engine:
            try:
                import asyncio
                loop = asyncio.get_running_loop()
                if loop.is_running():
                    loop.create_task(self._async_engine.dispose())
                else:
                    asyncio.run(self._async_engine.dispose())
            except RuntimeError:
                import asyncio
                asyncio.run(self._async_engine.dispose())
        logger.info("Database engines disposed")


db_manager = DatabaseManager()


def get_db() -> Session:
    db = db_manager.sync_session()
    try:
        yield db
    finally:
        db.close()


async def get_async_db() -> AsyncGenerator[AsyncSession, None]:
    async with db_manager.async_session_scope() as session:
        yield session


async def transactional(func: Callable[..., R]) -> Callable[..., R]:
    async def wrapper(*args, **kwargs) -> R:
        async with db_manager.async_session_scope() as session:
            kwargs["db"] = session
            return await func(*args, **kwargs)
    return wrapper
