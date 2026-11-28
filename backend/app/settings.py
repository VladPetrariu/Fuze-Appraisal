"""Settings read from environment variables and the repo-root .env file.

The README tells everyone to `cp .env.example .env` at the repo root, so the root .env is read
both when the server runs from backend/ ("../.env") and from the repo root (".env").
Blank values copied from .env.example count as unset, so the defaults below apply.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",  # other tools' keys in the shared .env are not ours to reject
    )

    # Claude API key. Needed from #6 on; /health and the sample routes work without it.
    ANTHROPIC_API_KEY: str = ""
    # 1 skips sign-in checks until #12 lands. Never set it on the public host after #12.
    AUTH_DISABLED: bool = False
    # Appraisals allowed per person per day (#12).
    MAX_CHECKS_PER_DAY: int = 20
    # The app's bundle ID, which Apple sign-in tokens must name as their audience (#12).
    APPLE_BUNDLE_ID: str = "ca.bchacks.fuzeappraisals"
    # Signs the session tokens the backend hands out (#12).
    SESSION_SECRET: str = ""


@lru_cache
def get_settings() -> Settings:
    """The settings for this process, read once. Tests override this dependency."""
    return Settings()
