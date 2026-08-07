import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

_hasher = PasswordHasher()


def generate_api_key(prefix: str) -> str:
    return f"{prefix}_{secrets.token_urlsafe(32)}"


def hash_key(raw_key: str) -> str:
    return _hasher.hash(raw_key)


def verify_key(raw_key: str, hashed: str) -> bool:
    try:
        return _hasher.verify(hashed, raw_key)
    except VerifyMismatchError:
        return False
