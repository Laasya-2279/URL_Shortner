from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import redirect, urls
from app.services.analytics import get_recorder
import app.models  # noqa: F401  (register models)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Schema is managed by Alembic (`alembic upgrade head`), not create_all.
    recorder = get_recorder()
    recorder.start()  # background thread that batches click events into Postgres
    yield
    recorder.stop()  # flush whatever is still queued


app = FastAPI(title="URL Shortener", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok"}


app.include_router(urls.router)
app.include_router(redirect.router)  # last, so /{short_code} does not shadow other routes
