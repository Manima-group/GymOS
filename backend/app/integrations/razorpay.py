"""Razorpay Payment Links + webhook signature check (no SDK needed).

Docs: https://razorpay.com/docs/api/payments/payment-links/ and https://razorpay.com/docs/webhooks/
"""
import hashlib
import hmac
from dataclasses import dataclass
from decimal import Decimal

import httpx

from app.core.config import get_settings
from app.integrations.common import ProviderError, ProviderNotConfigured


@dataclass
class Keys:
    key_id: str
    key_secret: str
    webhook_secret: str = ""


def platform_keys() -> Keys | None:
    s = get_settings()
    if s.razorpay_key_id and s.razorpay_key_secret and s.razorpay_webhook_secret:
        return Keys(s.razorpay_key_id, s.razorpay_key_secret, s.razorpay_webhook_secret)
    return None


def create_payment_link(keys: Keys, *, amount: Decimal, description: str, reference_id: str,
                        customer: dict, notes: dict | None = None, callback_url: str | None = None,
                        notify_sms: bool = False, expire_by: int | None = None) -> dict:
    """Returns Razorpay's payment link object ({id, short_url, status, ...})."""
    if not (keys and keys.key_id and keys.key_secret):
        raise ProviderNotConfigured("Razorpay keys are not set")
    body: dict = {
        "amount": int((amount * 100).to_integral_value()), "currency": "INR", "accept_partial": False,
        "description": description[:2048], "reference_id": reference_id[:40],
        "customer": {k: v for k, v in customer.items() if v},
        "notify": {"sms": notify_sms, "email": False}, "reminder_enable": False, "notes": notes or {},
    }
    if callback_url:
        body["callback_url"], body["callback_method"] = callback_url, "get"
    if expire_by:
        body["expire_by"] = expire_by
    resp = httpx.post(f"{get_settings().razorpay_base_url}/payment_links", json=body, timeout=15,
                      auth=(keys.key_id, keys.key_secret))
    if resp.status_code >= 400:
        try:
            msg = resp.json().get("error", {}).get("description", "")
        except ValueError:
            msg = resp.text[:200]
        raise ProviderError(f"Razorpay {resp.status_code}: {msg}")
    return resp.json()


def cancel_payment_link(keys: Keys, link_id: str) -> None:
    httpx.post(f"{get_settings().razorpay_base_url}/payment_links/{link_id}/cancel", timeout=15,
               auth=(keys.key_id, keys.key_secret))


def verify_webhook(raw_body: bytes, signature: str | None, secret: str) -> bool:
    if not (signature and secret):
        return False
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)
