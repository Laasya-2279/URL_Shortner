import re
import secrets
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.url import Url

BASE62 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
ALIAS_RE = re.compile(r"^[A-Za-z0-9_-]{3,16}$")
RESERVED = {"api", "docs", "redoc", "openapi.json", "health", "static", "admin"}


class AliasInvalid(Exception):
    pass


class AliasTaken(Exception):
    pass


class CodeGenerationFailed(Exception):
    pass


def generate_code(length: int | None = None) -> str:
    """Random base62 code. 62^7 is about 3.5 trillion, so collisions are rare but handled."""
    length = length or settings.code_length
    return "".join(secrets.choice(BASE62) for _ in range(length))


def validate_alias(alias: str) -> None:
    if not ALIAS_RE.match(alias) or alias.lower() in RESERVED:
        raise AliasInvalid("Alias must be 3-16 chars of letters, digits, '-' or '_' and not reserved")


def create_short_url(
    db: Session,
    long_url: str,
    alias: str | None = None,
    expires_at: datetime | None = None,
) -> Url:
    if alias:
        validate_alias(alias)
        url = Url(short_code=alias, long_url=long_url, is_custom=True, expires_at=expires_at)
        db.add(url)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise AliasTaken(alias)
        return url

    # ADR-001: random code, rely on the UNIQUE constraint, retry on collision.
    for _ in range(settings.max_code_retries):
        url = Url(short_code=generate_code(), long_url=long_url, expires_at=expires_at)
        db.add(url)
        try:
            db.commit()
            return url
        except IntegrityError:
            db.rollback()
    raise CodeGenerationFailed()


def get_by_code(db: Session, code: str) -> Url | None:
    return db.execute(select(Url).where(Url.short_code == code)).scalar_one_or_none()


def disable(db: Session, url: Url) -> None:
    url.is_active = False
    db.commit()
