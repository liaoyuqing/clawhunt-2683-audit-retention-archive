"""Signed caller identity for the audit HTTP surface.

An unauthenticated plaintext role header is never trusted. Callers must present
an X-Agent-Token whose value is:

    <agent_id>.<role>.<ts>.<sig>

where ts is a unix timestamp (seconds) and
sig = hmac_sha256(secret, "<agent_id>|<role>|<ts>") rendered as lowercase hex.
The role only takes effect after the signature and the freshness window both
check out, so a client cannot promote itself to archive_job or admin by editing
a header.

The shared secret is read ONLY from the environment (AUDIT_TOKEN_SECRET); the
freshness window defaults to AUDIT_TOKEN_TTL_SECONDS (300s). When the secret is
absent the application refuses to start (fail closed) rather than falling back
to trusting plaintext headers.
"""
import hashlib
import hmac
import os
import time

ROLE_WHITELIST = frozenset({"admin", "archive_job", "auditor", "normal"})

_secret: str | None = None
_ttl_seconds: int = 300


class IdentityError(Exception):
    """Raised when a caller token is missing, malformed, stale or forged."""


def configure(secret: str | None, ttl_seconds: int | None = None) -> None:
    """Bind the signing secret. An empty secret is a configuration error."""
    global _secret, _ttl_seconds
    if not secret:
        raise RuntimeError(
            "AUDIT_TOKEN_SECRET is not configured; refusing to start in an "
            "unauthenticated mode"
        )
    _secret = secret
    if ttl_seconds is not None:
        _ttl_seconds = int(ttl_seconds)


def is_configured() -> bool:
    return bool(_secret)


def _signature(secret: str, agent_id: str, role: str, ts: str) -> str:
    material = "%s|%s|%s" % (agent_id, role, ts)
    return hmac.new(secret.encode("utf-8"), material.encode("utf-8"), hashlib.sha256).hexdigest()


def mint_token(agent_id: str, role: str, *, secret: str | None = None,
               ttl_seconds: int | None = None, now: int | None = None) -> str:
    """Issue a token. Used by tests and by trusted internal callers."""
    key = _secret if secret is None else secret
    if not key:
        raise IdentityError("no signing secret configured")
    if role not in ROLE_WHITELIST:
        raise IdentityError("role %r is not allowed" % role)
    stamp = int(time.time() if now is None else now)
    ts = str(stamp)
    return "%s.%s.%s.%s" % (agent_id, role, ts, _signature(key, agent_id, role, ts))


def verify_token(token: str, *, now: int | None = None) -> tuple[str, str]:
    """Return (agent_id, role) or raise IdentityError. Never trusts the role
    segment until the HMAC and the freshness window both pass."""
    if not _secret:
        raise IdentityError("identity layer is not configured")
    if not token or not token.strip():
        raise IdentityError("missing token")
    parts = token.strip().split(".")
    if len(parts) != 4:
        raise IdentityError("malformed token")
    agent_id, role, ts, sig = parts
    if not agent_id or not role or not ts or not sig:
        raise IdentityError("malformed token")
    if role not in ROLE_WHITELIST:
        raise IdentityError("role %r is not allowed" % role)
    expected = _signature(_secret, agent_id, role, ts)
    if not hmac.compare_digest(expected, sig):
        raise IdentityError("bad signature")
    try:
        stamp = int(ts)
    except ValueError:
        raise IdentityError("bad timestamp")
    current = int(time.time() if now is None else now)
    if abs(current - stamp) > _ttl_seconds:
        raise IdentityError("token expired")
    return agent_id, role


def env_secret() -> str:
    return os.environ.get("AUDIT_TOKEN_SECRET", "")


def env_ttl() -> int:
    return int(os.environ.get("AUDIT_TOKEN_TTL_SECONDS", "300"))
