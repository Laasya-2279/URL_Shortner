from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.cache import get_cache, get_or_load
from app.core.config import settings
from app.core.db import get_db
from app.services import shortener
from app.services.analytics import get_recorder

router = APIRouter(tags=["redirect"])


@router.get("/{short_code}")
def redirect(
    short_code: str,
    request: Request,
    db: Session = Depends(get_db),
    cache=Depends(get_cache),
    recorder=Depends(get_recorder),
):
    def load_from_db():
        url = shortener.get_by_code(db, short_code)
        if url is None:
            raise HTTPException(404, "Not found")
        if not url.is_active or url.is_expired():
            raise HTTPException(410, "Link expired or disabled")
        return url.long_url, url.expires_at

    long_url = get_or_load(cache, short_code, load_from_db, settings.single_flight_enabled)

    # Analytics is fire-and-forget: queue an event, never wait on the database (ADR-005).
    recorder.record(
        short_code,
        request.headers.get("referer"),
        request.headers.get("user-agent"),
        request.client.host if request.client else None,
    )
    # ADR-004: 302 so browsers do not cache the redirect and analytics keep working.
    return RedirectResponse(long_url, status_code=302)
