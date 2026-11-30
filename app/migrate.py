"""Run the Alembic migration chain programmatically.

The migration chain under migrations/ is the single authoritative source of the
database schema. Tests and the demo bootstrap their throwaway databases through
run_upgrade() instead of calling Base.metadata.create_all, so the schema they
exercise is exactly the one an integrator gets from `alembic upgrade head`.

The connection URL is taken from the caller or the DATABASE_URL environment
variable; no credentials are ever stored in this module.
"""
import os
import sys

from alembic import command
from alembic.config import Config

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ALEMBIC_INI = os.path.join(REPO_ROOT, "alembic.ini")


def _config(url: str | None) -> Config:
    config = Config(ALEMBIC_INI)
    config.set_main_option("script_location", os.path.join(REPO_ROOT, "migrations"))
    if url:
        os.environ["DATABASE_URL"] = url
    if not os.environ.get("DATABASE_URL"):
        raise RuntimeError("DATABASE_URL is not set for migration")
    return config


def run_upgrade(url: str | None = None, revision: str = "head") -> None:
    """Upgrade the database to *revision* (default: head)."""
    config = _config(url)
    if REPO_ROOT not in sys.path:
        sys.path.insert(0, REPO_ROOT)
    command.upgrade(config, revision)


def run_downgrade(url: str | None = None, revision: str = "-1") -> None:
    """Downgrade the database by *revision* (default: one step)."""
    config = _config(url)
    if REPO_ROOT not in sys.path:
        sys.path.insert(0, REPO_ROOT)
    command.downgrade(config, revision)
