"""Environment-driven settings."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./data/voiceguard.db"
    api_key: str | None = None
    hash_secret: str = "dev-only-change-me"
    max_upload_bytes: int = 10 * 1024 * 1024
    max_bulk_items: int = 1000
    log_level: str = "INFO"

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ
        return cls(
            database_url=env.get("VOICEGUARD_DATABASE_URL", cls.database_url),
            api_key=env.get("VOICEGUARD_API_KEY") or None,
            hash_secret=env.get("VOICEGUARD_HASH_SECRET", cls.hash_secret),
            max_upload_bytes=int(env.get("VOICEGUARD_MAX_UPLOAD_BYTES", cls.max_upload_bytes)),
            max_bulk_items=int(env.get("VOICEGUARD_MAX_BULK_ITEMS", cls.max_bulk_items)),
            log_level=env.get("VOICEGUARD_LOG_LEVEL", cls.log_level),
        )
