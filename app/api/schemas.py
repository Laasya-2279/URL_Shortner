from datetime import datetime

from pydantic import AnyHttpUrl, BaseModel, Field, field_validator

from app.core.config import settings


class CreateUrlRequest(BaseModel):
    long_url: AnyHttpUrl
    alias: str | None = Field(default=None, max_length=16)
    expires_at: datetime | None = None

    @field_validator("long_url")
    @classmethod
    def check_length(cls, v):
        if len(str(v)) > settings.max_url_length:
            raise ValueError(f"URL longer than {settings.max_url_length} characters")
        return v


class UrlResponse(BaseModel):
    short_code: str
    short_url: str
    long_url: str
    is_custom: bool
    created_at: datetime
    expires_at: datetime | None
    is_active: bool


class ReferrerCount(BaseModel):
    referrer: str
    clicks: int


class StatsResponse(BaseModel):
    short_code: str
    total_clicks: int
    clicks_last_24h: int
    top_referrers: list[ReferrerCount]
