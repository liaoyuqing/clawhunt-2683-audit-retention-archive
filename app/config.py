"""Runtime configuration.

Every setting is read from the environment; nothing is baked into the source
tree. Secrets must never be written to files, logs or archive bodies.
"""
import os
from dataclasses import dataclass

DEFAULT_RETENTION_MONTHS = 18
DEFAULT_ARCHIVE_ROOT = "archive_store"
DEFAULT_TOKEN_TTL_SECONDS = 300


@dataclass(frozen=True)
class Settings:
    database_url: str
    archive_storage_root: str
    archive_bucket: str
    audit_retention_months: int
    redis_url: str
    archive_compression: str
    audit_token_secret: str = ""
    audit_token_ttl_seconds: int = DEFAULT_TOKEN_TTL_SECONDS


def load_settings(environ=None) -> Settings:
    env = os.environ if environ is None else environ
    return Settings(
        database_url=env.get("DATABASE_URL", ""),
        archive_storage_root=env.get("ARCHIVE_STORAGE_ROOT", DEFAULT_ARCHIVE_ROOT),
        archive_bucket=env.get("ARCHIVE_BUCKET", "audit-archive"),
        audit_retention_months=int(
            env.get("AUDIT_RETENTION_MONTHS", str(DEFAULT_RETENTION_MONTHS))
        ),
        redis_url=env.get("REDIS_URL", ""),
        archive_compression=env.get("ARCHIVE_COMPRESSION", "gzip"),
        audit_token_secret=env.get("AUDIT_TOKEN_SECRET", ""),
        audit_token_ttl_seconds=int(
            env.get("AUDIT_TOKEN_TTL_SECONDS", str(DEFAULT_TOKEN_TTL_SECONDS))
        ),
    )
