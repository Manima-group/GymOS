"""GST helpers for member invoices: place of supply and the CGST/SGST vs IGST split.

A gym's state comes from the first two digits of its GSTIN (or billing_settings["state_code"] when it has no
GSTIN). A member whose state is different (set on the member, or taken from their own GSTIN) is an
inter-state supply: the whole tax is IGST. Otherwise half is CGST and half SGST.
"""
import re
from decimal import ROUND_HALF_UP, Decimal

# GST state codes (as printed on GSTINs).
STATES: dict[str, str] = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand",
    "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim",
    "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura",
    "17": "Meghalaya", "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh",
    "23": "Madhya Pradesh", "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra",
    "29": "Karnataka", "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry",
    "35": "Andaman and Nicobar Islands", "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh",
}
GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z0-9]{10}[0-9A-Z]Z[0-9A-Z]$")
SAC_FITNESS = "999723"  # SAC for health club and fitness centre services
TWO = Decimal("0.01")


def valid_gstin(v: str | None) -> bool:
    return bool(v) and bool(GSTIN_RE.match(v)) and v[:2] in STATES


def state_of_gstin(v: str | None) -> str | None:
    return v[:2] if v and len(v) >= 2 and v[:2] in STATES else None


def gym_state(org) -> str | None:
    return state_of_gstin(org.gstin) or (org.billing_settings or {}).get("state_code") or None


def member_state(member) -> str | None:
    return state_of_gstin(getattr(member, "gstin", None)) or getattr(member, "state_code", None) or None


def is_interstate(org, member) -> bool:
    g, m = gym_state(org), member_state(member)
    return bool(g and m and g != m)


def split(tax: Decimal, igst: bool) -> dict[str, Decimal]:
    """{"cgst", "sgst", "igst"} that add up exactly to tax."""
    tax = Decimal(tax or 0)
    if igst:
        return {"cgst": Decimal(0), "sgst": Decimal(0), "igst": tax}
    cgst = (tax / 2).quantize(TWO, ROUND_HALF_UP)
    return {"cgst": cgst, "sgst": tax - cgst, "igst": Decimal(0)}


def add_tax(amount: Decimal, rate: Decimal) -> Decimal:
    """Price with GST added on top (tax-exclusive plans)."""
    return (Decimal(amount) * (100 + Decimal(rate)) / 100).quantize(TWO, ROUND_HALF_UP)
