from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://shortener:shortener@localhost:5432/shortener"
    redis_url: str = "redis://localhost:6379/0"
    base_url: str = "http://localhost:8000"
    code_length: int = 7
    max_code_retries: int = 5
    max_url_length: int = 2048
    cache_enabled: bool = True  # set CACHE_ENABLED=false to benchmark without the cache
    cache_ttl_seconds: int = 3600
    redis_timeout_seconds: float = 0.2


settings = Settings()
