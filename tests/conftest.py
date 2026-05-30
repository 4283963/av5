from __future__ import annotations

import asyncio
from typing import AsyncGenerator, Generator, Optional

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import (
    AppConfig,
    DatabaseConfig,
    Environment,
    Settings,
    override_settings,
)
from app.database import Base, db_manager, get_async_db
from app.main import create_app


class TestDatabaseConfig(DatabaseConfig):
    url_override: Optional[str] = Field(default=None)

    @property
    def url(self) -> str:  # type: ignore[override]
        if self.url_override:
            return self.url_override
        return super().url


@pytest.fixture(scope="session")
def test_settings() -> Settings:
    test_db_config = TestDatabaseConfig(
        host="localhost",
        port=3306,
        user="root",
        password="",
        name="payment_gateway_test",
        url_override="sqlite+aiosqlite:///./test_payment_gateway.db",
    )

    settings = Settings(
        app=AppConfig(
            env=Environment.TESTING,
            host="0.0.0.0",
            port=8000,
            log_level="error",
        ),
        db=test_db_config,  # type: ignore[arg-type]
    )
    override_settings(settings)
    db_manager.initialize()
    return settings


@pytest.fixture(scope="session")
def sync_engine(test_settings: Settings):
    engine = db_manager.sync_engine
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)


@pytest.fixture(scope="session")
def async_engine(test_settings: Settings, sync_engine):
    return db_manager.async_engine


@pytest.fixture(scope="session")
def async_session_factory(async_engine) -> async_sessionmaker[AsyncSession]:
    return db_manager._async_session_factory  # type: ignore[return-value]


@pytest_asyncio.fixture
async def db_session(async_session_factory: async_sessionmaker[AsyncSession]) -> AsyncGenerator[AsyncSession, None]:
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


@pytest.fixture
def app(test_settings: Settings):
    return create_app()


@pytest.fixture
def client(app, db_session: AsyncSession):
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_async_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def event_loop() -> Generator[asyncio.AbstractEventLoop, None, None]:
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()
