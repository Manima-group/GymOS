"""Manima admin: which server-side integrations are configured (credentials come from env, never shown)."""
from fastapi import APIRouter, Depends

from app.core.config import get_settings
from app.core.crypto import secrets_available
from app.core.deps import require_platform_admin
from app.integrations import razorpay
from app.modules.notify import TEMPLATES, provider_ready

router = APIRouter(prefix="/platform/integrations", tags=["platform"], dependencies=[Depends(require_platform_admin)])


def _rls_on() -> bool:
    from app.core import rls
    from app.core.db import engine
    with engine.connect() as c:
        return rls.available(c)


@router.get("")
def integration_status():
    s = get_settings()
    return {
        "email": {"provider": s.email_provider, "ready": provider_ready("email"),
                  "help": "Set EMAIL_PROVIDER=smtp and SMTP_HOST, SMTP_USER, SMTP_PASSWORD, SMTP_FROM."},
        "sms": {"provider": s.sms_provider, "ready": provider_ready("sms"),
                "templates_mapped": sorted(s.msg91_templates),
                "templates_missing": sorted(set(TEMPLATES) - set(s.msg91_templates) - {"owner_daily_summary",
                                                                                       "saas_renewal_due",
                                                                                       "saas_suspended"}),
                "otp_ready": provider_ready("sms", "otp") or provider_ready("whatsapp", "otp"),
                "help": "Set SMS_PROVIDER=msg91, MSG91_AUTH_KEY and MSG91_TEMPLATES (DLT-approved Flow ids)."},
        "whatsapp": {"provider": s.whatsapp_provider, "ready": provider_ready("whatsapp"),
                     "templates_mapped": sorted(s.whatsapp_templates),
                     "help": "Set WHATSAPP_PROVIDER=meta, WHATSAPP_TOKEN, WHATSAPP_PHONE_NUMBER_ID and "
                             "WHATSAPP_TEMPLATES (approved template names)."},
        "razorpay_saas": {"ready": razorpay.platform_keys() is not None,
                          "webhook_url": f"{s.public_api_url.rstrip('/')}/api/v1/webhooks/razorpay/platform",
                          "help": "Set RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET, RAZORPAY_WEBHOOK_SECRET so gyms can "
                                  "pay their Gym-OS subscription online."},
        "gym_secrets": {"ready": secrets_available(),
                        "help": "Set SECRETS_KEY (long random string) so gyms can connect their own Razorpay."},
        "row_level_security": {"ready": _rls_on(),
                               "help": "Installed by 'alembic upgrade head'. If it shows as off, the database user "
                                       "can't create roles: grant CREATEROLE, then run python -m app.core.rls_install."},
        "error_tracking": {"provider": "sentry" if s.sentry_dsn else "", "ready": bool(s.sentry_dsn),
                           "help": "Set SENTRY_DSN (free at sentry.io) and restart the API."},
        "templates": TEMPLATES,
    }
