"""Keeps Gymozo's shared WhatsApp/SMS number safe from one gym's misuse. Everything here runs by itself;
Manima only gets an alert and can switch a gym's messages off.

Every gym sends from the same Manima number. Fixed-wording templates (renewal reminders, receipts, codes)
can't be misused, but the gym's own wording (template gym_message: bulk messages and reworded automations)
can. If members block or report those, Meta lowers the number's quality rating and can limit or ban the
number for every gym. So the gym's own wording goes through four checks:

1. Content filter (check_text): abusive, adult, hateful, political and gambling words in English, Hindi and
   Telugu (Latin letters and their own scripts), links other than the gym's own pages, and phone numbers
   other than the gym's own. A blocked message is refused with the reason and logged (MessageBlock).
   Five blocked tries in a day hold the gym's own-wording messages until the next day and alert Manima.
2. Daily limits (check_send): bulk sends and own-wording messages per gym per day. New gyms start low; the
   higher limits apply once a gym has sent its own wording for 14 days with nothing blocked in that time.
   With Meta's daily limit for the number known, own wording never uses more than half of it.
3. Quality watch (record_quality): the hourly job reads Meta's quality rating for the number. YELLOW, RED
   or a flagged/restricted number pauses own-wording messages for every gym; GREEN resumes them.
4. Manima's switch per gym (Organization.messaging["off"]): "free_text" stops the gym's own wording,
   "all" stops every WhatsApp/SMS from the gym. Owners accept short message rules before their first use.

Reminders, receipts and login codes keep working through 2 and 3: automations fall back to the standard
approved wording instead of being dropped.
"""
import re
import unicodedata
from datetime import datetime, time, timedelta, timezone
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import utcnow

IST = ZoneInfo("Asia/Kolkata")
PAID_CHANNELS = ("whatsapp", "sms")
FREE_TEXT = "gym_message"
RULES_VERSION = 1
MESSAGE_RULES = [
    "Send messages only to your own members and enquiries, about your gym.",
    "No abusive, adult, hateful, political, religious or gambling content.",
    "No links except your gym's own pages, and no phone numbers except your gym's.",
    "Stop messaging anyone who asks you to.",
    "Gymozo checks every message, limits how many go out each day, and can pause or switch off "
    "messages from a gym that breaks these rules.",
]

DEFAULTS = {
    "new_gym_days": 14,            # own wording for this many days with nothing blocked = established gym
    "new_bulk_per_day": 1,         # bulk sends a day, new gym
    "new_messages_per_day": 200,   # own-wording messages a day, new gym
    "bulk_per_day": 3,
    "messages_per_day": 1000,
    "blocked_tries_per_day": 5,    # then the gym's own wording is held until tomorrow and Manima is alerted
    "recent_ended_days": 30,       # bulk WhatsApp/SMS reach live members and those whose membership ended lately
    "number_share_percent": 50,    # most of Meta's daily limit for the number that own wording may use
    "auto_pause": True,            # pause own wording when the number's quality drops
    "manual_pause": False,         # Manima paused own wording for every gym
}
LIMIT_KEYS = [k for k, v in DEFAULTS.items() if isinstance(v, int) and not isinstance(v, bool)]
BAD_QUALITY = {"YELLOW", "RED"}
BAD_STATUS = {"FLAGGED", "RESTRICTED"}
TIER_LIMITS = {"TIER_50": 50, "TIER_250": 250, "TIER_1K": 1000, "TIER_2K": 2000, "TIER_10K": 10000,
               "TIER_100K": 100000, "TIER_UNLIMITED": None}


class MessageRefused(Exception):
    def __init__(self, message: str, kind: str = "limit"):
        super().__init__(message)
        self.message, self.kind = message, kind


# ======================= content filter =======================
# Whole words (after lower-casing and undoing look-alike characters like 0->o, @->a)
WORDS = {
    "abusive": """
        ass arse arsehole asshole dick cock pussy prick twat wanker bollocks wtf stfu dumbass jackass idiot moron
        scumbag douche douchebag
        chutiya chutiye chutia chootiya madarchod maderchod madarchod behenchod bhenchod benchod bhenchod
        bhosdike bhosdi bhosadi bhosdiwale gandu gaandu gaand gand lund lauda lavda lawda lodu loda randi
        harami haramkhor haramzada haramzade kamina kamine kutta kutte kutiya kuttiya bhadwa bhadwe chinal
        jhatu jhaatu chodu bakchod bakchodi suar saala saale
        dengu dengey denga dengutha dengichuko lanja lanjakoduka lanjakodaka lanjodaka lanjodka modda puku pooku
        erripuka erripooka vedava vedhava sulli nakodaka
    """,
    "hate": """
        nigger nigga faggot fag tranny chamar bhangi katua katwa jihadi paki sanghi hijra hijde kojja
    """,
    "adult": """
        sex sexual porn porno nude nudes naked xxx escort escorts callgirl callgirls hookup onlyfans boob boobs
        tits viagra horny erotic stripper
    """,
    "gambling": """
        casino betting satta matka rummy lottery jackpot 1xbet dafabet bet365 bitcoin crypto cryptocurrency
        forex
    """,
    "political": """
        voting election elections electoral bjp congress tdp ysrcp ycp brs trs janasena aimim cpi
        cpm rss modi kcr ktr chandrababu owaisi kejriwal manifesto
    """,
}
# Word beginnings that only start bad words (fucking, motherfucker, bitches, retarded ...)
STEMS = {
    "abusive": "fuck motherf shit bitch bastard cunt whore slut retard madarch behench bhench bhosd chutiy lanjak",
    "hate": "nigger faggot",
    "adult": "porn masturbat pornograph",
    "gambling": "cryptocurr",
}
PHRASES = {
    "abusive": ["teri maa", "teri ma ki", "maa ki", "nee amma", "nee yamma", "son of a bitch"],
    "adult": ["call girl", "happy ending"],
    "gambling": ["teen patti", "earn money from home", "double your money"],
    "political": ["vote for", "rahul gandhi", "amit shah", "pawan kalyan", "shiv sena", "chandra babu",
                  "jagan mohan", "revanth reddy", "narendra modi"],
}
# Hindi (Devanagari) and Telugu script words: also match with endings added (Telugu joins endings on)
SCRIPT = {
    "abusive": "चूतिया चुतिया मादरचोद बहनचोद भेनचोद भोसड़ी भोसडी गांडू गांड लंड लौड़ा लौडा रंडी हरामी हरामखोर हरामज़ादा "
               "कमीना कमीने भड़वा भडवा चिनाल "
               "దెంగ లంజ మొడ్డ పూకు ఎర్రిపూకు వెధవ సుల్లి నీయమ్మ నీ అమ్మ",
    "hate": "कटुआ हिजड़ा కొజ్జ",
    "adult": "सेक्स पोर्न नंगी సెక్స్ పోర్న్",
    "gambling": "सट्टा जुआ కేసినో",
    "political": "चुनाव वोट भाजपा कांग्रेस ఎన్నికలు ఓటు టీడీపీ వైసీపీ జనసేన",
}
KIND_LABEL = {"abusive": "abusive language", "hate": "hateful words", "adult": "adult content",
              "gambling": "gambling or money schemes", "political": "politics"}


def _split(s: str) -> set[str]:
    return set(s.split())


def _squeeze(w: str) -> str:
    """fuuuuck -> fuck, chuuutiya -> chutiya (only runs of three or more, so 'ass' stays 'ass')."""
    return re.sub(r"(.)\1{2,}", r"\1", w)


_WORDS = {k: _split(v) for k, v in WORDS.items()}
_STEMS = {k: tuple(_split(v)) for k, v in STEMS.items()}
_SCRIPT = {k: [w for w in v.split() if w] for k, v in SCRIPT.items()}
LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s", "!": "i"})
URL_RE = re.compile(r"(?i)\b(?:https?://|www\.)\S+|\b[a-z0-9][a-z0-9-]*(?:\.[a-z0-9-]+)*\."
                    r"(?:com|in|co|net|org|ly|io|me|xyz|info|link|app|site|online|shop|store|club|top|live|fun|"
                    r"page|gl|gg|tk|ml|ga|cf|biz|cc|ws|to|tv|vip|win|bet|loan)\b(?:/\S*)?")
PHONE_RE = re.compile(r"(?<![\d+])\+?\d(?:[\s-]?\d){9,12}(?!\d)")
EMAIL_RE = re.compile(r"\S+@\S+\.\S+")
ALLOWED_HOSTS = {"instagram.com", "facebook.com", "fb.com", "youtube.com", "youtu.be", "maps.google.com",
                 "maps.app.goo.gl", "g.page", "manima.co.in"}
SPACED_RE = re.compile(r"\b(?:[a-z][\s.\-_*]){2,}[a-z]\b")


def _normal(text: str) -> str:
    t = unicodedata.normalize("NFKC", text).lower()
    t = re.sub(r"[​-‍﻿]", "", t)  # zero-width characters used to hide words
    return t


def _latin_tokens(t: str) -> tuple[list[str], str]:
    t = SPACED_RE.sub(lambda m: re.sub(r"[\s.\-_*]", "", m.group(0)), t)  # f.u.c.k / f u c k
    raw = re.findall(r"[a-z0-9@$!]+", t)
    # look-alike characters only inside words (sh1t, @ss), so prices like 500 stay numbers
    tokens = [re.sub(r"[^a-z0-9]", "", w.translate(LEET)) if re.search(r"[a-z]", w) else w for w in raw]
    tokens = [w for w in tokens if w]
    return tokens, " " + " ".join(tokens) + " "


def bad_words(text: str) -> list[tuple[str, str]]:
    """[(word as found, kind)] for words that aren't allowed."""
    t = _normal(text)
    tokens, joined = _latin_tokens(re.sub(r"https?://\S+|www\.\S+", " ", t))
    found: list[tuple[str, str]] = []
    for tok in tokens:
        for cand in {tok, _squeeze(tok)}:
            kind = next((k for k, ws in _WORDS.items() if cand in ws), None) or \
                next((k for k, st in _STEMS.items() if cand.startswith(st)), None)
            if kind:
                found.append((tok, kind))
                break
    squeezed = " " + " ".join(_squeeze(x) for x in tokens) + " "
    for kind, phrases in PHRASES.items():
        for p in phrases:
            if f" {p} " in joined or f" {p} " in squeezed:
                found.append((p, kind))
    script_tokens = re.findall(r"[ऀ-ॿఀ-౿]+", t)
    script_joined = " " + " ".join(script_tokens) + " "
    for kind, words in _SCRIPT.items():
        for w in words:
            if (" " in w and w in script_joined) or any(tok.startswith(w) for tok in script_tokens):
                found.append((w, kind))
    seen, out = set(), []
    for w, k in found:
        if w not in seen:
            seen.add(w)
            out.append((w, k))
    return out


def _host(url: str) -> str:
    u = url if "://" in url else "http://" + url
    host = (urlparse(u).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _allowed_host(host: str, own: set[str]) -> bool:
    return any(host == h or host.endswith("." + h) for h in ALLOWED_HOSTS | own)


def _digits(p: str | None) -> str:
    d = "".join(c for c in (p or "") if c.isdigit())
    return d[-10:]


def check_text(db: Session, org, text: str) -> list[str]:
    """Reasons this gym's own wording can't go out from the shared number ([] = fine)."""
    from app.models import Branch

    problems: list[str] = []
    words = bad_words(text)
    if words:
        kinds = sorted({KIND_LABEL[k] for _, k in words})
        shown = ", ".join(f'"{w}"' for w, _ in words[:5])
        problems.append(f"It has words that aren't allowed in messages from Gymozo's number ({', '.join(kinds)}): "
                        f"{shown}.")
    s = get_settings()
    own = {h for h in (_host(s.public_base_url), (org.custom_domain or "").lower(),
                       _host((org.branding or {}).get("website") or "")) if h}
    no_email = EMAIL_RE.sub(" ", text)
    bad_links = [m.group(0) for m in URL_RE.finditer(no_email) if not _allowed_host(_host(m.group(0)), own)]
    if bad_links:
        problems.append(f"Links to other websites can't be sent ({bad_links[0]}). Only your gym's own pages, "
                        "Instagram, Facebook, YouTube and Google Maps links are allowed.")
    own_phones = {_digits(org.phone)} | {_digits(p) for p in db.scalars(
        select(Branch.phone).where(Branch.org_id == org.id, Branch.phone.is_not(None)))}
    other = [m.group(0) for m in PHONE_RE.finditer(no_email)
             if _digits(m.group(0))[:1] in "6789" and _digits(m.group(0)) not in own_phones]
    if other:
        problems.append(f"Only your gym's own phone number can go in a message ({other[0].strip()} isn't one of "
                        "your gym's numbers in Settings).")
    return problems


# ======================= settings =======================
def get_value(db: Session, key: str) -> dict:
    from app.models import PlatformSetting
    row = db.get(PlatformSetting, key)
    return dict(row.value or {}) if row else {}


def set_value(db: Session, key: str, value: dict) -> None:
    from app.models import PlatformSetting
    row = db.get(PlatformSetting, key)
    if row:
        row.value, row.updated_at = value, utcnow()
    else:
        db.add(PlatformSetting(key=key, value=value))
    db.flush()


def limits(db: Session) -> dict:
    return {**DEFAULTS, **{k: v for k, v in get_value(db, "messaging").items() if k in DEFAULTS}}


def quality(db: Session) -> dict:
    return get_value(db, "whatsapp_quality")


def paused(db: Session, lim: dict | None = None) -> str | None:
    """Why own-wording messages are paused for every gym right now, or None."""
    lim = lim or limits(db)
    if lim["manual_pause"]:
        return "Manima has paused gym-written messages for all gyms for now."
    q = quality(db)
    if lim["auto_pause"] and (q.get("rating") in BAD_QUALITY or q.get("status") in BAD_STATUS):
        return ("Gym-written messages are paused for all gyms while the quality of Gymozo's WhatsApp number "
                "recovers. Reminders and receipts still go out.")
    return None


def org_off(org) -> str | None:
    """'free_text' or 'all' when Manima switched this gym's messages off."""
    off = (org.messaging or {}).get("off")
    return off if off in ("free_text", "all") else None


def rules_accepted(org) -> bool:
    return (org.messaging or {}).get("rules_version", 0) >= RULES_VERSION


# ======================= daily limits =======================
def _today_start() -> datetime:
    return datetime.combine(datetime.now(IST).date(), time.min, tzinfo=IST).astimezone(timezone.utc)


def _usage(db: Session, org_id: int) -> dict:
    from app.models import MessageBlock, MessageCampaign, Notification
    start = _today_start()
    return {
        "bulk": db.scalar(select(func.count()).select_from(MessageCampaign).where(
            MessageCampaign.org_id == org_id, MessageCampaign.channel.in_(PAID_CHANNELS),
            MessageCampaign.created_at >= start)) or 0,
        "messages": db.scalar(select(func.count()).select_from(Notification).where(
            Notification.org_id == org_id, Notification.template == FREE_TEXT,
            Notification.channel.in_(PAID_CHANNELS), Notification.created_at >= start)) or 0,
        "blocked": db.scalar(select(func.count()).select_from(MessageBlock).where(
            MessageBlock.org_id == org_id, MessageBlock.created_at >= start)) or 0,
    }


def established(db: Session, org_id: int, lim: dict) -> tuple[bool, datetime | None]:
    """(established?, when the higher limits start). Established = own wording sent for new_gym_days with
    nothing blocked in that time."""
    from app.models import MessageBlock, Notification
    days = timedelta(days=lim["new_gym_days"])
    first = db.scalar(select(func.min(Notification.created_at)).where(
        Notification.org_id == org_id, Notification.template == FREE_TEXT, Notification.channel.in_(PAID_CHANNELS),
        Notification.status == "sent"))
    last_block = db.scalar(select(func.max(MessageBlock.created_at)).where(MessageBlock.org_id == org_id))
    starts = [d + days for d in (first, last_block) if d]
    if not first:
        return False, None
    when = max(starts)
    return when <= utcnow(), when


def number_room(db: Session) -> int | None:
    """Own-wording WhatsApp messages still allowed today for all gyms together (None = no limit known)."""
    from app.models import Notification
    q = quality(db)
    tier = TIER_LIMITS.get(q.get("tier") or "")
    if not tier:
        return None
    lim = limits(db)
    from app.core.db import SessionLocal
    with SessionLocal() as gdb:  # all gyms together: outside this gym's row-level security
        used = gdb.scalar(select(func.count()).select_from(Notification).where(
            Notification.template == FREE_TEXT, Notification.channel == "whatsapp",
            Notification.created_at >= _today_start())) or 0
    return max(tier * lim["number_share_percent"] // 100 - used, 0)


def status(db: Session, org) -> dict:
    """What the owner sees on the Growth page: limits, today's use, pauses, rules."""
    lim = limits(db)
    est, since = established(db, org.id, lim)
    use = _usage(db, org.id)
    off = org_off(org)
    held = use["blocked"] >= lim["blocked_tries_per_day"]
    return {
        "rules": MESSAGE_RULES, "rules_accepted": rules_accepted(org),
        "established": est, "higher_limits_from": since if not est else None,
        "new_gym_days": lim["new_gym_days"],
        "bulk_per_day": lim["bulk_per_day" if est else "new_bulk_per_day"],
        "messages_per_day": lim["messages_per_day" if est else "new_messages_per_day"],
        "used_today": use, "recent_ended_days": lim["recent_ended_days"],
        "paused": paused(db, lim),
        "off": ("Manima has switched off messages written by your gym. Reminders and receipts still go out."
                if off == "free_text" else
                "Manima has switched off WhatsApp and SMS messages for your gym." if off == "all" else None),
        "held": ("Too many messages were blocked today, so messages in your own words are on hold until "
                 "tomorrow." if held else None),
    }


def check_send(db: Session, org, count: int, bulk: bool) -> None:
    """Raise MessageRefused when this gym can't send `count` own-wording WhatsApp/SMS messages now."""
    lim = limits(db)
    why = paused(db, lim)
    if why:
        raise MessageRefused(why, "paused")
    off = org_off(org)
    if off:
        raise MessageRefused("Manima has switched off messages written by your gym. Contact Manima support.", "off")
    use = _usage(db, org.id)
    if use["blocked"] >= lim["blocked_tries_per_day"]:
        raise MessageRefused("Too many messages were blocked today, so messages in your own words are on hold "
                             "until tomorrow.", "held")
    est, _ = established(db, org.id, lim)
    bulk_cap = lim["bulk_per_day" if est else "new_bulk_per_day"]
    msg_cap = lim["messages_per_day" if est else "new_messages_per_day"]
    if bulk and use["bulk"] >= bulk_cap:
        raise MessageRefused(f"Your gym can send {bulk_cap} group message{'s' if bulk_cap != 1 else ''} a day by "
                             "WhatsApp/SMS, and today's is used. Try again tomorrow, or send from the desk phone.")
    if use["messages"] + count > msg_cap:
        left = max(msg_cap - use["messages"], 0)
        raise MessageRefused(f"Your gym can send {msg_cap} messages in its own words a day and has {left} left "
                             "today. Pick a smaller group or try again tomorrow."
                             + ("" if est else f" The limit goes up after {lim['new_gym_days']} days of "
                                                "messages with nothing blocked."))
    room = number_room(db)
    if room is not None and count > room:
        raise MessageRefused("Gymozo's WhatsApp number has reached today's limit for gym-written messages. "
                             "Try again tomorrow. Reminders and receipts still go out.")


def log_block(db: Session, org, *, user_id: int | None, channel: str, source: str, text: str,
              reasons: list[str]) -> None:
    """Record a blocked message; on the gym's Nth block today, alert Manima once."""
    from app.models import MessageBlock
    db.add(MessageBlock(org_id=org.id, user_id=user_id, channel=channel, source=source, text=text[:1000],
                        reason=" ".join(reasons)[:1000]))
    db.flush()
    lim = limits(db)
    if _usage(db, org.id)["blocked"] == lim["blocked_tries_per_day"]:
        alert_admins(db, f"{org.name} had {lim['blocked_tries_per_day']} messages blocked today. Their "
                         "own-wording messages are on hold until tomorrow. Check the blocked messages in the "
                         "Manima console.", f"held:{org.id}:{datetime.now(IST).date()}")


def refuse_text(db: Session, org, *, user_id: int | None, channel: str, source: str, text: str) -> None:
    """Check the gym's wording; log and raise MessageRefused when it isn't allowed."""
    problems = check_text(db, org, text)
    if problems:
        log_block(db, org, user_id=user_id, channel=channel, source=source, text=text, reasons=problems)
        db.commit()  # keep the log even though the request fails
        raise MessageRefused("This message can't be sent. " + " ".join(problems), "blocked")


# ======================= alerts and quality =======================
def alert_admins(db: Session, text: str, key: str) -> None:
    """Email every Manima admin (once per key). Uses its own session: a gym request runs under row-level
    security and can't write rows that belong to no gym."""
    from app.core.db import SessionLocal
    from app.models import User
    from app.modules.notify import queue
    with SessionLocal() as adb:
        for u in adb.scalars(select(User).where(User.is_platform_admin.is_(True), User.is_active.is_(True),
                                                User.email.is_not(None))):
            queue(adb, org_id=None, channel="email", recipient=u.email, template="platform_alert",
                  payload={"text": text}, dedupe_key=f"alert:{key}:{u.id}")
        adb.commit()


def record_quality(db: Session, data: dict | None, error: str = "") -> dict:
    """Store what Meta said about the number; pause/resume and alert Manima when it changes."""
    before = quality(db)
    now = utcnow().isoformat()
    if data is None:
        q = {**before, "checked_at": now, "error": error}
    else:
        q = {"rating": (data.get("quality_rating") or "UNKNOWN").upper(),
             "tier": data.get("messaging_limit_tier") or "", "status": (data.get("status") or "").upper(),
             "number": data.get("display_phone_number") or "", "checked_at": now, "error": ""}
        bad = q["rating"] in BAD_QUALITY or q["status"] in BAD_STATUS
        was_bad = before.get("rating") in BAD_QUALITY or before.get("status") in BAD_STATUS
        q["since"] = before.get("since") if bad == was_bad and before.get("since") else now
        if bad and not was_bad:
            alert_admins(db, f"Gymozo's WhatsApp number quality is {q['rating']} (status {q['status'] or 'n/a'}). "
                             "Gym-written messages are paused for all gyms. Reminders and receipts still go out. "
                             "Check the blocked messages and recent bulk sends in the Manima console.",
                         f"quality-bad:{now[:13]}")
        elif was_bad and not bad:
            alert_admins(db, "Gymozo's WhatsApp number quality is back to GREEN. Gym-written messages are "
                             "going out again.", f"quality-ok:{now[:13]}")
    set_value(db, "whatsapp_quality", q)
    return q


def check_whatsapp_quality(db: Session) -> dict | None:
    """Hourly: ask Meta for the number's quality rating and messaging limit."""
    s = get_settings()
    if s.whatsapp_provider not in ("meta", "cloud_api") or not (s.whatsapp_token and s.whatsapp_phone_number_id):
        return None
    from app.integrations import whatsapp
    try:
        data = whatsapp.number_health()
    except Exception as e:  # noqa: BLE001 - a Meta hiccup must not stop the hourly job
        return record_quality(db, None, str(e)[:300])
    return record_quality(db, data)
