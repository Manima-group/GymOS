"""Request-level safety nets: body size limit, security headers, and clean errors instead of crashes."""
import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError, OperationalError
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import get_settings

log = logging.getLogger("gymos")


def configure_logging() -> None:
    """One log line per event on stdout (time, level, logger, message), picked up by Docker/journald.
    Stack traces of unexpected errors go here, never to the browser."""
    if log.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False

# Bigger allowance for the Excel/CSV member import and white-label images (each endpoint stops at 5 MB of file data).
UPLOAD_PATHS = ("/api/v1/members/import", "/api/v1/branding/upload")
UPLOAD_MAX = 6 * 1024 * 1024


class BodySizeLimit:
    """Reject request bodies over the limit (413) before they are read into memory.
    Checks Content-Length up front and also counts streamed (chunked) bodies."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = UPLOAD_MAX if scope["path"].startswith(UPLOAD_PATHS) else get_settings().max_body_bytes
        for k, v in scope.get("headers", []):
            if k == b"content-length":
                try:
                    if int(v) > limit:
                        return await _too_large(scope, receive, send)
                except ValueError:
                    return await _too_large(scope, receive, send)
        seen = 0

        async def limited() -> Message:
            nonlocal seen
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > limit:
                    raise _BodyTooLarge()
            return msg

        try:
            await self.app(scope, limited, send)
        except _BodyTooLarge:
            await _too_large(scope, receive, send)


class _BodyTooLarge(Exception):
    pass


async def _too_large(scope: Scope, receive: Receive, send: Send) -> None:
    await JSONResponse({"detail": {"code": "too_large", "message": "Request is too large."}}, 413)(scope, receive, send)


SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}


def install(app: FastAPI) -> None:
    configure_logging()
    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        if request.url.path.endswith("/receipt"):
            # printable receipts: our own inline styles and the print button only, no outside scripts
            response.headers.setdefault("Content-Security-Policy",
                                        "default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
                                        "script-src 'unsafe-inline'; frame-ancestors 'none'")
        else:
            response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        if get_settings().is_prod:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if request.url.path.startswith("/api/v1/") and request.method == "GET":
            response.headers.setdefault("Cache-Control", "no-store")  # private gym data: never cache in proxies
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, exc: RequestValidationError):
        # Say which field is wrong and why, but don't echo submitted values (passwords, OTPs) or internals back.
        errors = [{k: e[k] for k in ("type", "loc", "msg") if k in e} for e in exc.errors()]
        return JSONResponse({"detail": jsonable_encoder(errors)}, status_code=422)

    @app.exception_handler(DataError)
    async def bad_value(request: Request, exc: DataError):
        # e.g. an id far beyond the database's integer range typed into a URL
        return JSONResponse({"detail": "Invalid value in the request"}, status_code=400)

    @app.exception_handler(OperationalError)
    async def db_down(request: Request, exc: OperationalError):
        log.exception("database unavailable")
        return JSONResponse({"detail": "Service is busy. Please try again in a minute."}, status_code=503,
                            headers={"Retry-After": "30"})

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        ref = uuid.uuid4().hex[:10]
        log.exception("unhandled error ref=%s %s %s", ref, request.method, request.url.path)
        if get_settings().sentry_dsn:
            try:
                import sentry_sdk
                sentry_sdk.set_tag("ref", ref)
                sentry_sdk.capture_exception(exc)
            except ImportError:
                pass
        # never send stack traces or SQL to the browser
        return JSONResponse({"detail": "Something went wrong. Please try again.", "ref": ref}, status_code=500)

    app.add_middleware(BodySizeLimit)
