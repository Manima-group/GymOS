"""Secure QR check-in rules. Every decision is made here, on the server; the phone only reports where it is.

A member scans the printed poster (/c/<branch code>), logs in, and the phone sends its GPS position and
accuracy. The server then checks, in order: membership in that gym, membership active and valid at that
branch, opening hours, one check-in per gap, and distance to the branch. Every attempt, accepted or
refused, is written to checkin_attempts for the owner's Check-in review. The phone's coordinates are never
stored: only the distance to the branch and the reported accuracy (India DPDP data minimisation).
"""
import math
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.core.config import get_settings

RADIUS_MIN, RADIUS_MAX, RADIUS_DEFAULT = 50, 1000, 150
GAP_MIN, GAP_MAX, GAP_DEFAULT = 1, 24, 4
HOURS_GRACE = timedelta(minutes=30)  # members may check in from 30 min before opening to 30 min after closing
ACCURACY_CAP_M = 100  # at most this much of the phone's reported accuracy is added to the radius
ACCURACY_MAX_M = 500  # worse than this: refuse and ask for precise location
LOW_ACCURACY_M = 100  # accepted check-ins with accuracy above this are flagged
NEAR_EDGE = 0.8  # accepted check-ins further than 80% of the radius are flagged
MANY_REFUSALS = 3  # refused attempts in the last 24 h before a success that get it flagged
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# reason code -> (HTTP status, what the member sees). Short, friendly, plain English, with what to do next.
REFUSALS: dict[str, tuple[int, str]] = {
    "not_a_member": (403, "This number isn't registered as a member of this gym. Please ask at the front desk."),
    "membership_inactive": (402, "Your membership isn't active. Please renew at the front desk."),
    "wrong_branch": (403, "Your membership is for a different branch. Please check in at your own branch "
                          "or ask the desk."),
    "outside_hours": (403, "The gym is closed right now, so check-in is off. Please come back during opening hours."),
    "qr_expired": (400, "This QR code has expired. Scan the live QR on the reception screen."),
    "location_denied": (403, "We need your location to check you in. Allow location for this site in your "
                             "browser settings and try again."),
    "location_inaccurate": (403, "Turn on GPS / precise location and try again."),
    "too_far": (403, "You need to be at the gym to check in."),
    "no_visits_left": (402, "You've used all the visits on your plan. Please renew at the front desk."),
    "dues_overdue": (402, "Your balance payment is overdue. Please clear it at the front desk to check in."),
}
REASONS = sorted([*REFUSALS, "duplicate"])
FLAGS = ["near_edge", "low_accuracy", "no_branch_location", "many_refusals"]


def tz() -> ZoneInfo:
    return ZoneInfo(get_settings().timezone)


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle (haversine) distance in metres."""
    r = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def rough_distance(m: float) -> str:
    """'4.2 km' / '650 m' for the member-facing message."""
    if m >= 1000:
        return f"{m / 1000:.1f} km"
    return f"{max(10, round(m / 10) * 10)} m"


def _t(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


def validate_hours(value: dict | None) -> dict | None:
    """Clean an opening-hours object or raise ValueError (the API turns it into a 422)."""
    if value is None:
        return None
    slots = value.get("slots") or []
    closed = value.get("closed_days") or []
    if not isinstance(slots, list) or not 1 <= len(slots) <= 3:
        raise ValueError("Add one to three opening times (for example 05:00 to 22:00)")
    clean = []
    for s in slots:
        if not isinstance(s, (list, tuple)) or len(s) != 2:
            raise ValueError("Each opening time needs a start and an end")
        try:
            a, b = _t(str(s[0])), _t(str(s[1]))
        except (ValueError, TypeError):
            raise ValueError("Times must look like 05:30 (24-hour clock)") from None
        if a == b:
            raise ValueError("Opening and closing time can't be the same")
        clean.append([a.strftime("%H:%M"), b.strftime("%H:%M")])
    if not isinstance(closed, list) or any(not isinstance(d, int) or not 0 <= d <= 6 for d in closed):
        raise ValueError("Closed days must be numbers from 0 (Monday) to 6 (Sunday)")
    if len(set(closed)) == 7:
        raise ValueError("The gym can't be closed every day")
    return {"slots": clean, "closed_days": sorted(set(closed))}


def is_open(hours: dict | None, now: datetime) -> bool:
    """True when `now` is inside opening hours, give or take 30 minutes. No hours set = always open.
    A slot whose end is before its start runs past midnight (e.g. 18:00-02:00)."""
    if not hours or not hours.get("slots"):
        return True
    local = now.astimezone(tz())
    closed = set(hours.get("closed_days") or [])
    for day_offset in (0, -1):  # today's slots, and yesterday's slots that run past midnight
        day = (local + timedelta(days=day_offset)).date()
        if day.weekday() in closed:
            continue
        for start_s, end_s in hours["slots"]:
            start = datetime.combine(day, _t(start_s), tzinfo=local.tzinfo)
            end = datetime.combine(day, _t(end_s), tzinfo=local.tzinfo)
            if end <= start:
                end += timedelta(days=1)
            if start - HOURS_GRACE <= local <= end + HOURS_GRACE:
                return True
    return False


def hours_text(hours: dict | None) -> str:
    if not hours or not hours.get("slots"):
        return ""
    def fmt(s: str) -> str:
        return _t(s).strftime("%I:%M %p").lstrip("0")
    text = ", ".join(f"{fmt(a)} to {fmt(b)}" for a, b in hours["slots"])
    closed = hours.get("closed_days") or []
    if closed:
        text += f" (closed {', '.join(DAY_NAMES[d] for d in closed)})"
    return text


@dataclass
class LocationResult:
    reason: str | None = None  # refusal code, None = passed
    message: str | None = None
    distance_m: int | None = None
    accuracy_m: int | None = None
    flags: list[str] = field(default_factory=list)


def check_location(*, branch_lat: float | None, branch_lng: float | None, radius_m: int, required: bool,
                   lat: float | None, lng: float | None, accuracy: float | None) -> LocationResult:
    """Distance rule. Effective allowance = radius + min(accuracy, 100 m); accuracy worse than 500 m is refused."""
    res = LocationResult(accuracy_m=round(accuracy) if accuracy is not None else None)
    has_branch = branch_lat is not None and branch_lng is not None
    has_phone = lat is not None and lng is not None
    if has_branch and has_phone:
        res.distance_m = round(distance_m(lat, lng, branch_lat, branch_lng))
    if not has_branch:
        res.flags.append("no_branch_location")
        return res
    if not required:
        return res
    if not has_phone:
        res.reason = "location_denied"
        return res
    acc = accuracy if accuracy is not None else float(ACCURACY_MAX_M)  # no accuracy reported: assume poor
    if acc > ACCURACY_MAX_M:
        res.reason = "location_inaccurate"
        return res
    allowance = radius_m + min(acc, ACCURACY_CAP_M)
    if res.distance_m > allowance:
        res.reason = "too_far"
        res.message = f"You seem to be {rough_distance(res.distance_m)} away. You need to be at the gym to check in."
        return res
    if res.distance_m > NEAR_EDGE * radius_m:
        res.flags.append("near_edge")
    if acc > LOW_ACCURACY_M:
        res.flags.append("low_accuracy")
    return res


def mask_phone(phone: str | None) -> str:
    """Only the last 4 digits, for roles other than the owner."""
    if not phone:
        return ""
    return "••••••" + phone[-4:]
