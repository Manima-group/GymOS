from fastapi import FastAPI

from app.core import hardening
from app.core.config import get_settings
from app.core.cors import GymDomainCORS
from app.core.db import engine
from app.modules import (
    attendance, auth, billing, branches, checkin_review, desk_tools, finance, insights, members, member_app, membership_tools, staff_tools, leads_board, growth, onboarding, online_payments, platform,
    platform_integrations, pos, programs, reports, setup, white_label, workouts,
)

settings = get_settings()
if settings.sentry_dsn:  # error tracking (optional): pip install sentry-sdk and set SENTRY_DSN
    try:
        import sentry_sdk
        sentry_sdk.init(dsn=settings.sentry_dsn, environment=settings.environment, send_default_pii=False,
                        traces_sample_rate=0.0)
    except ImportError:
        import logging
        logging.getLogger("gymos").warning("SENTRY_DSN is set but sentry-sdk isn't installed")
app = FastAPI(title="Gymozo API", version="0.1.0",
              description="Multi-tenant gym management SaaS — powered by Manima AI Tech Solutions",
              # production: no interactive docs and no public API schema (they map every endpoint for attackers)
              docs_url=None if settings.is_prod else "/docs",
              redoc_url=None if settings.is_prod else "/redoc",
              openapi_url=None if settings.is_prod else "/openapi.json")
hardening.install(app)
# Only our own web app may call the API from a browser (plus the white-label gyms' own domains, see
# core/cors.py). Auth is a Bearer token (not cookies), so no credentials.
app.add_middleware(GymDomainCORS, allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
                   allow_credentials=False, allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                   allow_headers=["Authorization", "Content-Type", "X-Org-Id"], max_age=600)

API = "/api/v1"
for m in (auth, onboarding, platform, platform_integrations, branches, members, billing, attendance, reports, setup,
          online_payments, desk_tools, finance, programs, workouts, pos, checkin_review, membership_tools, insights, member_app, staff_tools, leads_board, growth,
          white_label):
    app.include_router(m.router, prefix=API)
app.include_router(leads_board.public, prefix=API)
app.include_router(white_label.public, prefix=API)


@app.get("/health")
def health():
    """Liveness: the API process is up."""
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    """Readiness: the API can reach the database. Point uptime monitors and load balancers here."""
    from fastapi.responses import JSONResponse
    from sqlalchemy import text
    try:
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        return JSONResponse({"status": "db_unavailable"}, status_code=503)
    return {"status": "ok"}
