"""WhatsApp Cloud API (Meta). Business-initiated messages must use approved templates.

WHATSAPP_TEMPLATES maps Gymozo template names to approved template names. Body parameters are sent in the
order the placeholders appear in the Gymozo template text (see notify.TEMPLATES).
"""
import httpx

from app.core.config import get_settings
from app.integrations.common import ProviderError, ProviderNotConfigured, template_vars


def _param(value) -> str:
    """Meta rejects template parameters containing new lines, tabs or more than 4 spaces in a row (error 132018),
    so a gym's multi-line message is sent on one line."""
    text = " ".join(str(value or "").split())
    return text or "-"


def configured() -> bool:
    s = get_settings()
    return bool(s.whatsapp_token and s.whatsapp_phone_number_id and s.whatsapp_templates)


def has_template(template: str) -> bool:
    return configured() and template in get_settings().whatsapp_templates


def send_template(phone: str, template: str, payload: dict) -> str:
    s = get_settings()
    if not (s.whatsapp_token and s.whatsapp_phone_number_id):
        raise ProviderNotConfigured("WHATSAPP_TOKEN / WHATSAPP_PHONE_NUMBER_ID are not set")
    name = s.whatsapp_templates.get(template)
    if not name:
        raise ProviderNotConfigured(f"No WhatsApp template mapped for '{template}' (WHATSAPP_TEMPLATES)")
    digits = "".join(c for c in phone if c.isdigit())
    to = digits if len(digits) > 10 else "91" + digits
    auth = template in ("otp", "password_reset") and s.whatsapp_otp_copy_button
    # Authentication templates have Meta's fixed wording ("{{1}} is your verification code.") with the code as
    # their only variable, so only the code is sent (password_reset's {minutes} is set as the template's expiry).
    keys = ["code"] if auth else template_vars(template)
    params = [{"type": "text", "text": _param(payload.get(k, ""))} for k in keys]
    tpl: dict = {"name": name, "language": {"code": s.whatsapp_language}}
    if params:
        tpl["components"] = [{"type": "body", "parameters": params}]
        if auth:  # authentication templates also need the code on the copy-code button
            tpl["components"].append({"type": "button", "sub_type": "url", "index": "0",
                                      "parameters": [{"type": "text", "text": str(payload.get("code", ""))}]})
    resp = httpx.post(
        f"https://graph.facebook.com/{s.whatsapp_api_version}/{s.whatsapp_phone_number_id}/messages",
        headers={"Authorization": f"Bearer {s.whatsapp_token}"}, timeout=10,
        json={"messaging_product": "whatsapp", "to": to, "type": "template", "template": tpl})
    if resp.status_code >= 400:
        try:
            msg = resp.json().get("error", {}).get("message", "")
        except ValueError:
            msg = resp.text[:200]
        raise ProviderError(f"WhatsApp {resp.status_code}: {msg}")
    try:
        return resp.json()["messages"][0]["id"]
    except (ValueError, KeyError, IndexError):
        return ""


def number_health() -> dict:
    """Meta's view of the sending number: quality_rating (GREEN/YELLOW/RED/UNKNOWN), messaging_limit_tier
    (TIER_250, TIER_1K, ...), status (CONNECTED/FLAGGED/RESTRICTED) and display_phone_number."""
    s = get_settings()
    if not (s.whatsapp_token and s.whatsapp_phone_number_id):
        raise ProviderNotConfigured("WHATSAPP_TOKEN / WHATSAPP_PHONE_NUMBER_ID are not set")
    resp = httpx.get(f"https://graph.facebook.com/{s.whatsapp_api_version}/{s.whatsapp_phone_number_id}",
                     params={"fields": "quality_rating,messaging_limit_tier,status,display_phone_number"},
                     headers={"Authorization": f"Bearer {s.whatsapp_token}"}, timeout=10)
    if resp.status_code >= 400:
        try:
            msg = resp.json().get("error", {}).get("message", "")
        except ValueError:
            msg = resp.text[:200]
        raise ProviderError(f"WhatsApp {resp.status_code}: {msg}")
    return resp.json()
