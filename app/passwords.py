"""Password hashing with the standard library (scrypt). No new dependency.

Stored form: scrypt$<n>$<r>$<p>$<salt_hex>$<hash_hex>. The cost parameters travel with each hash, so they can be
raised later without invalidating hashes already stored. Passwords are never logged or returned.
"""
import hashlib
import hmac
import secrets

MIN_LENGTH = 12
MAX_LENGTH = 256  # bounds the work an attacker can force on the server
N = 2**14
R = 8
P = 1
DKLEN = 32
SCHEME = "scrypt"


class PasswordError(ValueError):
    """Raised with a message that is safe to show the user."""


def _derive(password, salt, n, r, p):
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=DKLEN,
                          maxmem=64 * 1024 * 1024)


def check_strength(password):
    if not isinstance(password, str):
        raise PasswordError("Enter a password.")
    if len(password) < MIN_LENGTH:
        raise PasswordError(f"Use at least {MIN_LENGTH} characters.")
    if len(password) > MAX_LENGTH:
        raise PasswordError(f"Use at most {MAX_LENGTH} characters.")


def hash_password(password):
    check_strength(password)
    salt = secrets.token_bytes(16)
    digest = _derive(password, salt, N, R, P)
    return f"{SCHEME}${N}${R}${P}${salt.hex()}${digest.hex()}"


def verify_password(password, stored):
    """True when the password matches. Malformed or missing hashes never match."""
    if not isinstance(password, str) or len(password) > MAX_LENGTH or not stored:
        return False
    try:
        scheme, n, r, p, salt_hex, digest_hex = stored.split("$")
        if scheme != SCHEME:
            return False
        candidate = _derive(password, bytes.fromhex(salt_hex), int(n), int(r), int(p))
        return hmac.compare_digest(candidate, bytes.fromhex(digest_hex))
    except (ValueError, TypeError):
        return False
