from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import redirect, urls
from app.core.db import Base, engine
import app.models  # noqa: F401  (register models)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Phase 1 only: create tables directly. Replaced by Alembic migrations next.
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="URL Shortener", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok"}


app.include_router(urls.router)
app.include_router(redirect.router)  # last, so /{short_code} does not shadow other routes
