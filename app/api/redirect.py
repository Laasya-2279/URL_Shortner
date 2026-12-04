from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.services import shortener

router = APIRouter(tags=["redirect"])


@router.get("/{short_code}")
def redirect(short_code: str, db: Session = Depends(get_db)):
    url = shortener.get_by_code(db, short_code)
    if url is None:
        raise HTTPException(404, "Not found")
    if not url.is_active or url.is_expired():
        raise HTTPException(410, "Link expired or disabled")
    # ADR-004: 302 so browsers do not cache the redirect and analytics keep working.
    return RedirectResponse(url.long_url, status_code=302)
