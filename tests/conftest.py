import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.cache import get_cache
from app.core.db import Base, get_db
from app.main import app


class FakeCache:
    """In-memory stand-in for RedisCache so tests never need Redis."""

    def __init__(self):
        self.store = {}

    def get_url(self, code):
        return self.store.get(code)

    def set_url(self, code, long_url, expires_at=None):
        self.store[code] = long_url

    def delete(self, code):
        self.store.pop(code, None)


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = Session()
    yield session
    session.close()


@pytest.fixture()
def fake_cache():
    return FakeCache()


@pytest.fixture()
def client(db_session, fake_cache):
    def override_db():
        yield db_session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_cache] = lambda: fake_cache
    yield TestClient(app, follow_redirects=False)
    app.dependency_overrides.clear()
