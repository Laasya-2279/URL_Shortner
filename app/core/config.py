from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://shortener:shortener@localhost:5432/shortener"
    base_url: str = "http://localhost:8000"
    code_length: int = 7
    max_code_retries: int = 5
    max_url_length: int = 2048


settings = Settings()
