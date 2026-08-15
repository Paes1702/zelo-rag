import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

_hasher = PasswordHasher()


def generate_api_key(prefix: str) -> str:
    return f"{prefix}_{secrets.token_urlsafe(32)}"


def generate_session_token() -> str:
    """32-byte random session token for the admin session cookie.

    Stored server-side only as its lookup hash (see `lookup_hash`) — the raw
    value lives only in the client's cookie, never in the database.
    """
    return secrets.token_urlsafe(32)


def hash_key(raw_key: str) -> str:
    """Slow, salted at-rest hash (argon2). Used when storing a freshly generated key."""
    return _hasher.hash(raw_key)


def lookup_hash(raw_key: str) -> str:
    """Fast, deterministic hash used as an *indexed* lookup key.

    API keys are 32-byte `secrets.token_urlsafe` values — high-entropy random
    secrets, not user-chosen passwords — so a plain SHA-256 digest is not
    brute-forceable and needs no KDF. Being deterministic (unsalted) is exactly
    what makes it indexable, which turns authentication into a single indexed
    row lookup instead of an O(N-tenants) argon2 scan.
    """
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def keys_match(raw_key: str, stored_lookup: str) -> bool:
    """Constant-time confirmation that `raw_key` hashes to `stored_lookup`."""
    return hmac.compare_digest(lookup_hash(raw_key), stored_lookup)


def verify_key(raw_key: str, hashed: str) -> bool:
    """Verify a raw key against its argon2 hash.

    Not used on the authentication hot path (see `lookup_hash`) — argon2 is
    deliberately slow, and running it inside an async request handler blocks the
    event loop for every concurrent request, including in-flight SSE streams.
    """
    try:
        return _hasher.verify(hashed, raw_key)
    except VerifyMismatchError:
        return False
