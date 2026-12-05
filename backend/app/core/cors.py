"""CORS that also lets white-label gyms' own domains (organizations.custom_domain) call the API.

The fixed list (CORS_ORIGINS) is checked first. An https origin whose host is a registered custom domain of a gym with
the white-label feature on is allowed too. Lookups are cached for a minute so a preflight doesn't hit the database
every time; a newly added domain starts working within that minute.
"""
import time
from urllib.parse import urlsplit

from starlette.middleware.cors import CORSMiddleware

_cache: dict[str, tuple[float, bool]] = {}
TTL = 60.0


def _domain_allowed(host: str) -> bool:
    now = time.monotonic()
    hit = _cache.get(host)
    if hit and now - hit[0] < TTL:
        return hit[1]
    from app.core.brand import org_for_domain
    from app.core.db import SessionLocal
    try:
        with SessionLocal() as db:
            ok = org_for_domain(db, host) is not None
    except Exception:  # noqa: BLE001 - a database hiccup must not open CORS, and must not crash the request
        ok = False
    if len(_cache) > 5000:
        _cache.clear()
    _cache[host] = (now, ok)
    return ok


def clear_cache() -> None:
    _cache.clear()


class GymDomainCORS(CORSMiddleware):
    def is_allowed_origin(self, origin: str) -> bool:
        if super().is_allowed_origin(origin):
            return True
        try:
            parts = urlsplit(origin)
        except ValueError:
            return False
        if parts.scheme != "https" or not parts.hostname or parts.port not in (None, 443) or parts.path:
            return False
        return _domain_allowed(parts.hostname)
