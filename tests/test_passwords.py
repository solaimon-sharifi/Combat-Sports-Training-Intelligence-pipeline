"""Password hashing checks. Passwords here are synthetic test values."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import passwords  # noqa: E402


def test_a_correct_password_verifies():
    stored = passwords.hash_password("synthetic-passphrase-1")
    assert passwords.verify_password("synthetic-passphrase-1", stored)


def test_a_wrong_password_does_not_verify():
    stored = passwords.hash_password("synthetic-passphrase-1")
    assert not passwords.verify_password("synthetic-passphrase-2", stored)
    assert not passwords.verify_password("", stored)


def test_the_plain_password_is_never_stored():
    secret = "synthetic-passphrase-1"
    assert secret not in passwords.hash_password(secret)


def test_each_hash_uses_a_fresh_salt():
    first = passwords.hash_password("synthetic-passphrase-1")
    second = passwords.hash_password("synthetic-passphrase-1")
    assert first != second
    assert passwords.verify_password("synthetic-passphrase-1", first)
    assert passwords.verify_password("synthetic-passphrase-1", second)


def test_the_cost_parameters_are_stored_with_the_hash():
    stored = passwords.hash_password("synthetic-passphrase-1")
    scheme, n, r, p, _salt, _digest = stored.split("$")
    assert (scheme, int(n), int(r), int(p)) == ("scrypt", passwords.N, passwords.R, passwords.P)


def test_a_hash_made_with_different_costs_still_verifies():
    # Simulates a future cost increase: an older hash keeps its own parameters.
    import hashlib
    import secrets

    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(b"synthetic-passphrase-1", salt=salt, n=2**10, r=8, p=1, dklen=32)
    stored = "$".join(["scrypt", "1024", "8", "1", salt.hex(), digest.hex()])
    assert passwords.verify_password("synthetic-passphrase-1", stored)


@pytest.mark.parametrize("bad", [
    "",
    "not-a-hash",
    "bcrypt$1$2$3$aa$bb",
    "scrypt$x$8$1$aa$bb",
    "scrypt$16384$8$1$zz$bb",
    "scrypt$16384$8$1$aa",
])
def test_malformed_stored_values_never_verify(bad):
    assert not passwords.verify_password("synthetic-passphrase-1", bad)


def test_short_passwords_are_refused_with_a_safe_message():
    with pytest.raises(passwords.PasswordError) as info:
        passwords.hash_password("short")
    assert str(info.value) == f"Use at least {passwords.MIN_LENGTH} characters."


def test_overlong_passwords_are_refused_before_any_work_is_done():
    with pytest.raises(passwords.PasswordError):
        passwords.hash_password("x" * (passwords.MAX_LENGTH + 1))
    assert not passwords.verify_password("x" * (passwords.MAX_LENGTH + 1), passwords.hash_password("synthetic-passphrase-1"))


def test_non_text_passwords_are_refused():
    with pytest.raises(passwords.PasswordError):
        passwords.hash_password(None)
    assert not passwords.verify_password(None, passwords.hash_password("synthetic-passphrase-1"))
