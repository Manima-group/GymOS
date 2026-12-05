"""Authenticator-app codes (TOTP, RFC 6238) for two-step login: Google Authenticator, Microsoft Authenticator,
Authy, 1Password... No extra dependency: 30-second steps, 6 digits, HMAC-SHA1 (what every app expects)."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

STEP, DIGITS = 30, 6


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _code(secret: str, step: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    off = digest[-1] & 0x0F
    n = (struct.unpack(">I", digest[off:off + 4])[0] & 0x7FFFFFFF) % 10 ** DIGITS
    return f"{n:0{DIGITS}d}"


def current_step(at: float | None = None) -> int:
    return int((at or time.time()) // STEP)


def verify(secret: str, code: str, last_step: int | None = None, at: float | None = None) -> int | None:
    """Return the matched time step (to store, so a code can't be used twice), or None.
    Accepts the previous, current and next step to allow for a phone clock that is a little off."""
    code = "".join(c for c in code if c.isdigit())
    if len(code) != DIGITS:
        return None
    now = current_step(at)
    for step in (now - 1, now, now + 1):
        if last_step is not None and step <= last_step:
            continue
        if hmac.compare_digest(_code(secret, step), code):
            return step
    return None


def otpauth_uri(secret: str, account: str, issuer: str = "Gymozo") -> str:
    return (f"otpauth://totp/{quote(issuer)}:{quote(account)}?secret={secret}&issuer={quote(issuer)}"
            f"&algorithm=SHA1&digits={DIGITS}&period={STEP}")


# --- storage: the secret is encrypted at rest (SECRETS_KEY, or JWT_SECRET when that isn't set) ---
def _fernet() -> Fernet:
    s = get_settings()
    key = (s.secrets_key or s.jwt_secret) + ":totp"
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(key.encode()).digest()))


def seal(secret: str) -> str:
    return _fernet().encrypt(secret.encode()).decode()


def unseal(token: str) -> str | None:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return None


# --- one-time backup codes, for a lost phone ---
def new_backup_codes(n: int = 8) -> list[str]:
    return [f"{secrets.randbelow(10 ** 8):08d}" for _ in range(n)]


def hash_backup(code: str) -> str:
    return hashlib.sha256((get_settings().jwt_secret + ":backup:" + code.replace("-", "").strip()).encode()).hexdigest()
