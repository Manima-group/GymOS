import hashlib
import hmac
import secrets
import time
from datetime import timedelta

import bcrypt
import jwt

from app.core.config import get_settings
from app.core.db import utcnow


def _pw_bytes(password: str) -> bytes:
    # bcrypt only uses the first 72 bytes. bcrypt>=5 raises on longer input (a 500 on login/signup), so cut
    # to 72 bytes ourselves: the same result older bcrypt gave, so existing hashes keep working.
    return password.encode()[:72]


# Compared against when the account doesn't exist, so a wrong login takes the same time either way
# (otherwise response time reveals which emails/phones have accounts).
_DUMMY_HASH = bcrypt.hashpw(b"gymos-timing-equaliser", bcrypt.gensalt()).decode()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(_pw_bytes(password), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str | None) -> bool:
    if not hashed:
        bcrypt.checkpw(_pw_bytes(password), _DUMMY_HASH.encode())
        return False
    return bcrypt.checkpw(_pw_bytes(password), hashed.encode())


def _token(sub: str, kind: str, delta: timedelta, extra: dict | None = None) -> str:
    s = get_settings()
    now = utcnow()
    payload = {"sub": sub, "type": kind, "iat": now, "exp": now + delta, **(extra or {})}
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm)


def _pwv(password_changed_at) -> dict:
    # "password version": tokens carry the time of the last password change they were issued after
    return {"pwv": password_changed_at.timestamp()} if password_changed_at else {}


def session_claims(user) -> dict:
    """What ties a token to the user's current sessions: password version + sign-out-everywhere counter."""
    return {**_pwv(user.password_changed_at), "tv": user.token_version or 0}


def create_access_token(user_id: int, extra: dict | None = None, password_changed_at=None) -> str:
    return _token(str(user_id), "access", timedelta(minutes=get_settings().access_token_minutes),
                  {**_pwv(password_changed_at), **(extra or {})})


def create_refresh_token(user_id: int, password_changed_at=None, extra: dict | None = None) -> str:
    return _token(str(user_id), "refresh", timedelta(days=get_settings().refresh_token_days),
                  {**_pwv(password_changed_at), **(extra or {})})


def create_mfa_token(user_id: int, claims: dict) -> str:
    """Short-lived proof that the password was right; only exchangeable for tokens with an authenticator code."""
    return _token(str(user_id), "mfa", timedelta(minutes=5), claims)


def decode_token(token: str, expected_type: str) -> dict:
    s = get_settings()
    payload = jwt.decode(token, s.jwt_secret, algorithms=[s.jwt_algorithm])
    if payload.get("type") != expected_type:
        raise jwt.InvalidTokenError("wrong token type")
    return payload


def token_is_stale(payload: dict, password_changed_at, token_version: int = 0) -> bool:
    """True if the token was issued before the user's last password change/reset or "sign out everywhere"."""
    if (payload.get("tv") or 0) != (token_version or 0):
        return True
    if not password_changed_at:
        return False
    return payload.get("pwv") != password_changed_at.timestamp()


def generate_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp(otp: str) -> str:
    return hashlib.sha256((get_settings().jwt_secret + otp).encode()).hexdigest()


def new_secret() -> str:
    return secrets.token_hex(16)


# --- Rotating QR (anti-cheat): HMAC of branch secret + time window ---
def rotating_qr_token(secret: str, at: float | None = None) -> str:
    window = int((at or time.time()) // get_settings().rotating_qr_window_seconds)
    return hmac.new(secret.encode(), str(window).encode(), hashlib.sha256).hexdigest()[:12]


def verify_rotating_qr_token(secret: str, token: str) -> bool:
    now = time.time()
    w = get_settings().rotating_qr_window_seconds
    # accept current and previous window to tolerate scan delay
    return any(hmac.compare_digest(rotating_qr_token(secret, now - i * w), token) for i in (0, 1))
