from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://shortener:shortener@localhost:5432/shortener"
    redis_url: str = "redis://localhost:6379/0"
    base_url: str = "http://localhost:8000"
    code_length: int = 7
    max_code_retries: int = 5
    max_url_length: int = 2048

    # cache
    cache_enabled: bool = True
    cache_ttl_seconds: int = 3600
    redis_timeout_seconds: float = 0.2
    breaker_failure_threshold: int = 3  # consecutive Redis failures before the circuit opens
    breaker_cooldown_seconds: float = 5.0
    single_flight_enabled: bool = True

    # analytics
    analytics_enabled: bool = True
    analytics_queue_size: int = 10000
    analytics_batch_size: int = 500
    analytics_flush_seconds: float = 1.0
    ip_hash_salt: str = "change-me"


settings = Settings()
