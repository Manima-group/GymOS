"""Notification channels + outbox. Providers are pluggable and inert until configured:

- email:    EMAIL_PROVIDER=smtp (SMTP_HOST/USER/PASSWORD; port 465 = SSL, otherwise STARTTLS)
- sms:      SMS_PROVIDER=msg91 (MSG91_AUTH_KEY + MSG91_TEMPLATES, DLT-approved)
- whatsapp: WHATSAPP_PROVIDER=meta (WhatsApp Cloud API: WHATSAPP_TOKEN, WHATSAPP_PHONE_NUMBER_ID,
            WHATSAPP_TEMPLATES with approved template names)
'log' (the default) only prints. A configured provider with a missing template marks the message
'skipped' (never charged) instead of failing the batch.
"""
import logging
import smtplib
from email.message import EmailMessage
from email.utils import formataddr, parseaddr

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.catalog import CHANNEL_CREDIT_COST
from app.core.brand import is_on
from app.core.config import get_settings
from app.core.entitlements import enabled_features
from app.core.db import utcnow
from app.integrations import msg91, whatsapp
from app.integrations.common import ProviderNotConfigured
from app.models import Notification, Organization

log = logging.getLogger("gymos.notify")

TEMPLATES = {
    "otp": "Your {brand} login OTP is {code}. Valid for 5 minutes.",
    "password_reset": "Your {brand} password reset code is {code}. Valid for {minutes} minutes. "
                      "If you didn't ask for this, ignore this message.",
    "renewal_due": "Hi {name}, your {plan} membership at {gym} expires on {end_date}. Renew to keep training!",
    "membership_expired": "Hi {name}, your membership at {gym} expired on {end_date}. Renew today to continue.",
    "dues_pending": "Hi {name}, ₹{amount} is pending for your {gym} membership. Please clear it at the desk.",
    "birthday": "Happy birthday {name}! 🎉 Wishing you a strong year ahead from {gym}.",
    "inactive": "Hi {name}, we missed you at {gym}! It's been {days} days. See you soon 💪",
    "class_cancelled": "Hi {name}, {class_name} at {gym} on {when} is cancelled. Sorry for the change!",
    "payment_link": "Hi {name}, pay ₹{amount} for your {gym} membership online: {url}",
    "payment_receipt": "Payment received: ₹{amount} (Invoice {invoice_no}) at {gym}. Thank you!",
    "owner_daily_summary": "{gym} today: {checkins} check-ins, ₹{revenue} collected, {expiring} memberships expiring in 7 days.",
    "owner_weekly_report": "{gym} last week: {summary} Details: {url}",
    "streak_nudge": "Hi {name}, {text} - {gym}",
    "owner_checkin_digest": "{gym} check-ins. {summary}. Review them here: {url}",
    # free text from the gym (bulk messages and reworded automations). WhatsApp/MSG91 need an approved
    # template named gym_message with one variable for the text.
    "gym_message": "{text}",
    "win_back": "Hi {name}, we miss you at {gym}! Come back this week{offer}.",
    "welcome": "Welcome to {gym}, {name}! Show your QR at the desk or scan the poster to check in. See you at the gym 💪",
    "referral_reward": "Hi {name}, your friend {friend} just joined {gym}! We've added {days} free days to your "
                       "membership. Thank you for spreading the word 🙌",
    "saas_renewal_due": "Your Gymozo {plan} subscription for {gym} renews on {date}. Amount ₹{amount}.",
    "saas_suspended": "Your Gymozo subscription for {gym} is suspended due to non-payment. Renew to restore access.",
    # to Manima's admins only (email): shared-number safety alerts (core/message_safety.py)
    "platform_alert": "Gymozo alert: {text}",
}


def render(template: str, payload: dict) -> str:
    try:
        # {brand} is the gym's name for a white-label gym (see core/brand.py), otherwise Gymozo
        return TEMPLATES[template].format(**{"brand": "Gymozo", **payload})
    except (KeyError, IndexError):
        return f"[{template}] {payload}"


def _send_email(to: str, text: str, subject: str, sender_name: str | None = None, reply_to: str | None = None) -> None:
    s = get_settings()
    msg = EmailMessage()
    sender = s.smtp_from
    if sender_name:  # white-label gym: its own name as the sender, our sending address underneath
        sender = formataddr((sender_name, parseaddr(s.smtp_from)[1]))
    msg["From"], msg["To"], msg["Subject"] = sender, to, subject
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(text)
    if not s.smtp_host:
        raise ProviderNotConfigured("SMTP_HOST is not set")
    if s.smtp_port == 465:
        with smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=10) as smtp:
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(msg)
        return
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=10) as smtp:
        smtp.starttls()
        if s.smtp_user:
            smtp.login(s.smtp_user, s.smtp_password)
        smtp.send_message(msg)


def send_now(channel: str, recipient: str, template: str, payload: dict, sender: tuple[str, str | None] | None = None) -> None:
    """sender: (name, reply-to address) for emails from a white-label gym, so they come from the gym, not Gymozo."""
    s = get_settings()
    text = render(template, payload)
    provider = {"email": s.email_provider, "sms": s.sms_provider, "whatsapp": s.whatsapp_provider}.get(channel, "log")
    if provider == "log":
        if s.is_prod:  # never pretend a message was delivered (or charge credits) in production
            raise ProviderNotConfigured(f"No {channel} provider configured")
        log.info("[%s -> %s] %s", channel, recipient, text)
        return
    if channel == "email" and provider == "smtp":
        name, reply_to = sender or (None, None)
        _send_email(recipient, text, subject=template.replace("_", " ").title(), sender_name=name, reply_to=reply_to)
        return
    if channel == "sms" and provider == "msg91":
        msg91.send_sms(recipient, template, payload)
        return
    if channel == "whatsapp" and provider in ("meta", "cloud_api"):
        whatsapp.send_template(recipient, template, payload)
        return
    raise ProviderNotConfigured(f"Provider {provider!r} for {channel} is not supported")


def provider_ready(channel: str, template: str | None = None) -> bool:
    """True when a real provider is configured for this channel (and template, when given)."""
    s = get_settings()
    if channel == "email":
        return s.email_provider == "smtp" and bool(s.smtp_host)
    if channel == "sms":
        return s.sms_provider == "msg91" and bool(s.msg91_auth_key) and (
            template is None or template in s.msg91_templates)
    if channel == "whatsapp":
        return s.whatsapp_provider in ("meta", "cloud_api") and bool(s.whatsapp_token and s.whatsapp_phone_number_id) \
            and (template is None or template in s.whatsapp_templates)
    return False


def free_text_ok(channel: str) -> bool:
    """Can this channel deliver the gym's own wording (template gym_message)? Always true in dev/log mode."""
    s = get_settings()
    provider = {"email": s.email_provider, "sms": s.sms_provider, "whatsapp": s.whatsapp_provider}.get(channel, "log")
    if provider == "log":
        return not s.is_prod
    return channel == "email" or provider_ready(channel, "gym_message")


def send_otp(phone: str, template: str, payload: dict) -> str:
    """Login/reset codes go out immediately (not via the outbox) and are never charged to a gym.
    SMS first; WhatsApp when only WhatsApp has the template; 'log' in dev. Returns the channel used."""
    channel = "whatsapp" if not provider_ready("sms", template) and provider_ready("whatsapp", template) else "sms"
    try:
        send_now(channel, phone, template, payload)
    except ProviderNotConfigured as e:
        log.warning("OTP not delivered to %s: %s", phone[-4:], e)
    except Exception:  # noqa: BLE001 - never 500 the login page because a provider hiccuped
        log.exception("OTP provider error")
    return channel


def queue(db: Session, *, org_id: int | None, channel: str, recipient: str, template: str,
          payload: dict, member_id: int | None = None, dedupe_key: str | None = None,
          campaign_id: int | None = None) -> bool:
    """Add to outbox. Returns False if a notification with the same dedupe_key already exists."""
    if dedupe_key and db.scalar(select(Notification.id).where(Notification.dedupe_key == dedupe_key)):
        return False
    try:
        with db.begin_nested():
            db.add(Notification(org_id=org_id, member_id=member_id, channel=channel, recipient=recipient,
                                template=template, payload=payload, dedupe_key=dedupe_key, campaign_id=campaign_id))
    except IntegrityError:
        return False
    return True


def dispatch_queued(db: Session, batch: int = 200) -> dict:
    """Send queued notifications, charging message credits for paid channels."""
    stats = {"sent": 0, "failed": 0, "skipped": 0}
    from app.core import message_safety as safety
    rows = list(db.scalars(select(Notification).where(Notification.status == "queued")
                           .order_by(Notification.id).limit(batch).with_for_update(skip_locked=True)))
    pause = safety.paused(db) if any(n.template == safety.FREE_TEXT for n in rows) else None
    for n in rows:
        cost = CHANNEL_CREDIT_COST.get(n.channel, 0)
        org = db.get(Organization, n.org_id) if n.org_id else None
        if n.channel in safety.PAID_CHANNELS:  # shared-number safety: never charged when held back
            off = safety.org_off(org) if org else None
            why = ("messages switched off for this gym by Manima" if off == "all" or (
                off == "free_text" and n.template == safety.FREE_TEXT) else
                   pause if n.template == safety.FREE_TEXT else None)
            if why:
                n.status, n.error = "skipped", why[:500]
                stats["skipped"] += 1
                continue
        if org and cost and org.message_credits < cost:
            n.status, n.error = "skipped", "insufficient message credits"
            stats["skipped"] += 1
            continue
        try:
            sender = None
            if org and n.channel == "email" and is_on(enabled_features(db, org)):
                sender = (org.name, org.email)
            send_now(n.channel, n.recipient, n.template, n.payload, sender)
            n.status, n.sent_at = "sent", utcnow()
            if org and cost:  # atomic decrement, safe with concurrent workers
                db.execute(update(Organization).where(Organization.id == org.id)
                           .values(message_credits=Organization.message_credits - cost))
                db.refresh(org)
            stats["sent"] += 1
        except ProviderNotConfigured as e:
            n.status, n.error = "skipped", str(e)[:500]
            stats["skipped"] += 1
        except Exception as e:  # noqa: BLE001 - provider errors must not stop the batch
            n.status, n.error = "failed", str(e)[:500]
            stats["failed"] += 1
    db.commit()
    return stats
