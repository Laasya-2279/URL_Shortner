from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.api.schemas import CreateUrlRequest, ReferrerCount, StatsResponse, UrlResponse
from app.core.cache import get_cache
from app.core.config import settings
from app.core.db import get_db
from app.models.click import ClickEvent
from app.models.url import Url, utcnow
from app.services import shortener

router = APIRouter(prefix="/api/v1/urls", tags=["urls"])


def to_response(url: Url) -> UrlResponse:
    return UrlResponse(
        short_code=url.short_code,
        short_url=f"{settings.base_url}/{url.short_code}",
        long_url=url.long_url,
        is_custom=url.is_custom,
        created_at=url.created_at,
        expires_at=url.expires_at,
        is_active=url.is_active,
    )


@router.post("", response_model=UrlResponse, status_code=201)
def create_url(body: CreateUrlRequest, db: Session = Depends(get_db)):
    if body.expires_at is not None:
        exp = body.expires_at
        if exp.tzinfo is None:
            raise HTTPException(400, "expires_at must include a timezone")
        if exp <= utcnow():
            raise HTTPException(400, "expires_at must be in the future")
    try:
        url = shortener.create_short_url(db, str(body.long_url), body.alias, body.expires_at)
    except shortener.AliasInvalid as e:
        raise HTTPException(400, str(e))
    except shortener.AliasTaken:
        raise HTTPException(409, "Alias already taken")
    except shortener.CodeGenerationFailed:
        raise HTTPException(503, "Could not generate a unique code, try again")
    return to_response(url)


@router.get("/{short_code}", response_model=UrlResponse)
def get_url(short_code: str, db: Session = Depends(get_db)):
    url = shortener.get_by_code(db, short_code)
    if url is None:
        raise HTTPException(404, "Not found")
    return to_response(url)


@router.get("/{short_code}/stats", response_model=StatsResponse)
def get_stats(short_code: str, db: Session = Depends(get_db)):
    """Click stats. Clicks are written asynchronously, so recent clicks can lag by about a second."""
    if shortener.get_by_code(db, short_code) is None:
        raise HTTPException(404, "Not found")
    for_code = ClickEvent.short_code == short_code
    total = db.scalar(select(func.count()).select_from(ClickEvent).where(for_code)) or 0
    since = utcnow() - timedelta(hours=24)
    recent = db.scalar(
        select(func.count()).select_from(ClickEvent).where(for_code, ClickEvent.clicked_at >= since)
    ) or 0
    rows = db.execute(
        select(ClickEvent.referrer, func.count().label("n"))
        .where(for_code, ClickEvent.referrer.isnot(None))
        .group_by(ClickEvent.referrer)
        .order_by(desc("n"))
        .limit(5)
    ).all()
    return StatsResponse(
        short_code=short_code,
        total_clicks=total,
        clicks_last_24h=recent,
        top_referrers=[ReferrerCount(referrer=r, clicks=n) for r, n in rows],
    )


@router.delete("/{short_code}", status_code=204)
def delete_url(short_code: str, db: Session = Depends(get_db), cache=Depends(get_cache)):
    url = shortener.get_by_code(db, short_code)
    if url is None:
        raise HTTPException(404, "Not found")
    shortener.disable(db, url)
    cache.delete(short_code)  # DB first, then invalidate; see ADR-002 for the race window
    return Response(status_code=204)
