import os
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str
    JWT_SECRET: str
    JWT_EXPIRE_HOURS: int = 12
    APP_TZ: str = "America/Denver"
    # Comma-separated origins; only needed when the frontend runs on another domain.
    CORS_ORIGINS: str = ""

    # Read-only token for the client's repos. Empty = the repo/commit fields are off.
    GITHUB_TOKEN: str = ""
    GITHUB_REPO_OWNER: str = "cmorenoTFA"
    # Manual repo list ("owner/name" or GitHub URL, comma-separated), used when there is no token.
    GITHUB_REPOS: str = ""

    @property
    def serverless(self) -> bool:
        return os.getenv("VERCEL") == "1"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if len(s.JWT_SECRET) < 32:
        raise RuntimeError("JWT_SECRET must be at least 32 characters")
    return s
