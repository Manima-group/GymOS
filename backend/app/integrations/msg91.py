"""MSG91 SMS via the Flow API (DLT-approved templates).

Each Gymozo template maps to an MSG91 Flow template id (MSG91_TEMPLATES). Variables are sent both by name
(e.g. `name`, `gym`) and positionally as VAR1, VAR2, ... so either template style works.
"""
import httpx

from app.core.config import get_settings
from app.integrations.common import ProviderNotConfigured, ProviderError, template_vars


def configured() -> bool:
    s = get_settings()
    return bool(s.msg91_auth_key and s.msg91_templates)


def send_sms(phone: str, template: str, payload: dict) -> str:
    s = get_settings()
    if not s.msg91_auth_key:
        raise ProviderNotConfigured("MSG91_AUTH_KEY is not set")
    flow_id = s.msg91_templates.get(template)
    if not flow_id:
        raise ProviderNotConfigured(f"No MSG91 template mapped for '{template}' (MSG91_TEMPLATES)")
    digits = "".join(c for c in phone if c.isdigit())
    mobile = digits if len(digits) > 10 else "91" + digits
    recipient: dict = {"mobiles": mobile}
    for i, key in enumerate(template_vars(template), start=1):
        value = str(payload.get(key, ""))[:30]  # DLT variables are limited to 30 chars
        recipient[key] = value
        recipient[f"VAR{i}"] = value
    resp = httpx.post(f"{s.msg91_base_url}/flow/", timeout=10,
                      headers={"authkey": s.msg91_auth_key, "accept": "application/json"},
                      json={"template_id": flow_id, "short_url": "0", "recipients": [recipient]})
    data = _json(resp)
    if resp.status_code >= 400 or data.get("type") == "error":
        raise ProviderError(f"MSG91 {resp.status_code}: {data.get('message') or resp.text[:200]}")
    return str(data.get("message", ""))


def _json(resp: httpx.Response) -> dict:
    try:
        data = resp.json()
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}
