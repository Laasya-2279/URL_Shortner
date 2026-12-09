import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.cache import get_cache
from app.core.db import Base, get_db
from app.main import app
from app.services.analytics import get_recorder
from tests.fakes import FakeCache, FakeRecorder


@pytest.fixture()
def session_factory():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.fixture()
def db_session(session_factory):
    session = session_factory()
    yield session
    session.close()


@pytest.fixture()
def fake_cache():
    return FakeCache()


@pytest.fixture()
def fake_recorder():
    return FakeRecorder()


@pytest.fixture()
def client(db_session, fake_cache, fake_recorder):
    def override_db():
        yield db_session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_cache] = lambda: fake_cache
    app.dependency_overrides[get_recorder] = lambda: fake_recorder
    # no `with` block: skip lifespan so tests never start the background thread or touch Postgres
    yield TestClient(app, follow_redirects=False)
    app.dependency_overrides.clear()
