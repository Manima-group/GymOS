"""Fixed-window rate limiting backed by Postgres, so limits hold across all API workers/containers.

Use `limit_ip(scope, limit, window)` as a route dependency, and `enforce(key, limit, window)` inside a
handler for per-identifier limits (per phone, per login). Old rows are cleaned up by the daily job.
"""
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from app.core.config import get_settings
from app.core.db import engine, utcnow
from app.models import RateLimitHit


def client_ip(request: Request) -> str:
    """The caller's IP. Behind our own proxy (TRUST_PROXY=true) use the address the proxy saw.

    X-Forwarded-For is "client-supplied, ..., address our proxy saw": anything to the left of the last
    entry can be typed in by the caller, so only the right-most entry is trusted. Taking the first entry
    let anyone dodge every rate limit by sending a different fake IP on each request.
    """
    s = get_settings()
    if s.trust_proxy:
        fwd = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
        if fwd:
            return fwd[-min(max(s.trusted_proxy_hops, 1), len(fwd))]
        real = request.headers.get("x-real-ip")
        if real:
            return real.strip()
    return request.client.host if request.client else "unknown"


def hit(key: str, window_seconds: int) -> tuple[int, int]:
    """Count one hit; returns (count in current window, seconds until the window resets)."""
    now = utcnow()
    epoch = int(now.timestamp())
    start = epoch - epoch % window_seconds
    window_start = datetime.fromtimestamp(start, tz=timezone.utc)
    stmt = insert(RateLimitHit).values(key=key[:200], window_start=window_start, count=1)
    stmt = stmt.on_conflict_do_update(index_elements=["key", "window_start"],
                                      set_={"count": RateLimitHit.count + 1}).returning(RateLimitHit.count)
    # own short transaction: counts must persist even if the request itself fails and rolls back
    with engine.begin() as conn:
        count = conn.execute(stmt).scalar_one()
    return count, start + window_seconds - epoch


def current_count(key: str, window_seconds: int) -> int:
    epoch = int(utcnow().timestamp())
    window_start = datetime.fromtimestamp(epoch - epoch % window_seconds, tz=timezone.utc)
    with engine.connect() as conn:
        return conn.execute(select(RateLimitHit.count).where(
            RateLimitHit.key == key[:200], RateLimitHit.window_start == window_start)).scalar() or 0


def enforce(key: str, limit: int, window_seconds: int, message: str | None = None) -> None:
    if not get_settings().rate_limit_enabled:
        return
    count, retry_after = hit(key, window_seconds)
    if count > limit:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            {"code": "rate_limited", "retry_after": retry_after,
             "message": message or f"Too many attempts. Please try again in {_human(retry_after)}."},
            headers={"Retry-After": str(retry_after)},
        )


def _human(seconds: int) -> str:
    return f"{seconds} seconds" if seconds < 90 else f"{round(seconds / 60)} minutes"


def limit_ip(scope: str, limit: int, window_seconds: int):
    """Route dependency: at most `limit` calls per client IP per window."""

    def dep(request: Request) -> None:
        enforce(f"{scope}:ip:{client_ip(request)}", limit, window_seconds)

    return Depends(dep)


def cleanup(older_than: timedelta = timedelta(days=1)) -> int:
    with engine.begin() as conn:
        return conn.execute(delete(RateLimitHit).where(RateLimitHit.window_start < utcnow() - older_than)).rowcount
