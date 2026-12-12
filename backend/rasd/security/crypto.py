"""Password hashing (Argon2id), token generation, keyed hashing and field encryption."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from rasd.config import get_settings

_hasher = PasswordHasher(time_cost=3, memory_cost=64 * 1024, parallelism=2)
# Used to equalise timing when the username does not exist.
_DUMMY_HASH = _hasher.hash("timing-equaliser-not-a-real-password")

COMMON_PASSWORDS = {
    "password1234", "123456789012", "qwertyuiop12", "passwordpassword", "administrator", "welcome12345",
    "letmein12345", "iloveyou1234", "changeme1234", "rasdrasdrasd",
}


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(stored_hash or _DUMMY_HASH, password) and stored_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(stored_hash: str) -> bool:
    return _hasher.check_needs_rehash(stored_hash)


def password_problems(password: str, username: str | None = None) -> list[str]:
    s = get_settings()
    problems = []
    if len(password) < s.password_min_length:
        problems.append("password.too_short")
    if len(password) > 256:
        problems.append("password.too_long")
    classes = sum(
        [any(c.islower() for c in password), any(c.isupper() for c in password), any(c.isdigit() for c in password),
         any(not c.isalnum() for c in password)]
    )
    if classes < 3:
        problems.append("password.too_simple")
    if password.lower() in COMMON_PASSWORDS:
        problems.append("password.common")
    if username and username.lower() in password.lower():
        problems.append("password.contains_username")
    return problems


def new_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def sha256_hex(value: str | bytes) -> str:
    if isinstance(value, str):
        value = value.encode()
    return hashlib.sha256(value).hexdigest()


def keyed_hash(value: str) -> str:
    """Deterministic HMAC for exact-identifier matching without storing the identifier in clear."""
    key = get_settings().secret_key.encode()
    normalized = "".join(ch for ch in value.upper() if ch.isalnum())
    return hmac.new(key, normalized.encode(), hashlib.sha256).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


@lru_cache
def _fernet() -> Fernet:
    raw = get_settings().field_encryption_key
    try:
        return Fernet(raw.encode())
    except (ValueError, TypeError):
        # Derive a valid Fernet key from an arbitrary secret (development convenience; production must
        # supply a proper 32-byte urlsafe base64 key, see .env.example).
        digest = hashlib.sha256(raw.encode()).digest()
        return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_field(value: str | None) -> str | None:
    if value is None:
        return None
    return _fernet().encrypt(value.encode()).decode()


def decrypt_field(token: str | None) -> str | None:
    if token is None:
        return None
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return None


def mask_identifier(value: str | None) -> str | None:
    if not value:
        return value
    return "•" * max(0, len(value) - 4) + value[-4:]
