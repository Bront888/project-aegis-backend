"""TOTP (RFC 6238) and recovery-code primitives. No third-party OTP library."""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken

from app import config

STEP_SECONDS = 30
DIGITS = 6
WINDOW = 1  # accept the previous and next step (clock drift)
ISSUER = "OSBRONT"
_RECOVERY_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no look-alikes


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _hotp(secret_b32: str, counter: int) -> str:
    padded = secret_b32 + "=" * (-len(secret_b32) % 8)
    key = base64.b32decode(padded, casefold=True)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % (10 ** DIGITS)
    return str(code).zfill(DIGITS)


def current_step(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // STEP_SECONDS)


def code_at(secret_b32: str, step: int) -> str:
    return _hotp(secret_b32, step)


def verify_code(secret_b32: str, code: str, last_step: int, now: float | None = None) -> int | None:
    """Return the matching time step, or None. A step at or before
    `last_step` is refused so a captured code cannot be replayed."""
    if not (code.isascii() and code.isdigit() and len(code) == DIGITS):
        return None
    step_now = current_step(now)
    matched = None
    for step in range(step_now - WINDOW, step_now + WINDOW + 1):
        # compare every candidate in constant time, keep the last match
        if hmac.compare_digest(_hotp(secret_b32, step), code) and step > last_step:
            matched = step
    return matched


def otpauth_uri(secret_b32: str, account: str) -> str:
    label = quote(f"{ISSUER}:{account}")
    return (
        f"otpauth://totp/{label}?secret={secret_b32}&issuer={quote(ISSUER)}"
        f"&algorithm=SHA1&digits={DIGITS}&period={STEP_SECONDS}"
    )


# ---- secret encryption at rest ----

def _fernet() -> Fernet:
    key = config.TOTP_ENCRYPTION_KEY
    if not key:
        key = base64.urlsafe_b64encode(
            hashlib.sha256(b"osbront-totp|" + config.SECRET_KEY.encode()).digest()
        ).decode()
    return Fernet(key.encode())


def encrypt_secret(secret_b32: str) -> str:
    return _fernet().encrypt(secret_b32.encode()).decode()


def decrypt_secret(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise ValueError("TOTP secret cannot be decrypted") from exc


# ---- recovery codes ----

def new_recovery_codes(count: int = 8) -> list[str]:
    def one() -> str:
        raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(8))
        return f"{raw[:4]}-{raw[4:]}"
    return [one() for _ in range(count)]


def normalize_recovery_code(code: str) -> str | None:
    cleaned = code.strip().lower().replace(" ", "")
    if len(cleaned) == 8 and "-" not in cleaned:
        cleaned = f"{cleaned[:4]}-{cleaned[4:]}"
    if len(cleaned) == 9 and cleaned[4] == "-" and all(
        c in _RECOVERY_ALPHABET for c in cleaned.replace("-", "")
    ):
        return cleaned
    return None


def hash_recovery_code(code: str) -> str:
    return hmac.new(config.SECRET_KEY.encode(), code.encode(), hashlib.sha256).hexdigest()
