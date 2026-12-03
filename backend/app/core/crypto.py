"""Encrypt per-gym secrets (e.g. a gym's own Razorpay key secret) at rest.

Needs SECRETS_KEY in the environment. Without it, features that store secrets stay off (inert).
"""
import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


class SecretsUnavailable(RuntimeError):
    pass


def _fernet() -> Fernet:
    key = get_settings().secrets_key
    if not key:
        raise SecretsUnavailable("SECRETS_KEY is not set on the server")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(key.encode()).digest()))


def secrets_available() -> bool:
    return bool(get_settings().secrets_key)


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as e:
        raise SecretsUnavailable("Stored secret can't be decrypted (SECRETS_KEY changed?)") from e


def mask(value: str | None, keep: int = 4) -> str:
    if not value:
        return ""
    return "•" * max(len(value) - keep, 4) + value[-keep:]
