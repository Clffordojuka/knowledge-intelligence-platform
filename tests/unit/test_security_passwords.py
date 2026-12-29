"""Regression coverage for password handling and Argon2id work factors."""

import pytest
from argon2 import PasswordHasher, extract_parameters
from argon2.low_level import Type

from app.security.passwords import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    hash_password,
    password_needs_rehash,
    validate_new_password,
    verify_password,
)

PASSWORD = "a synthetic long passphrase"


def test_hash_uses_explicit_argon2id_parameters():
    encoded = hash_password(PASSWORD)
    params = extract_parameters(encoded)

    assert params.type is Type.ID
    assert params.version == 19
    assert params.memory_cost == 32768
    assert params.time_cost == 3
    assert params.parallelism == 1
    assert params.salt_len == 16
    assert params.hash_len == 32
    assert PASSWORD not in encoded
    assert not password_needs_rehash(encoded)


def test_hashes_use_independent_salts():
    first = hash_password(PASSWORD)
    second = hash_password(PASSWORD)

    assert first != second
    assert verify_password(PASSWORD, first)
    assert verify_password(PASSWORD, second)


def test_wrong_password_does_not_authenticate():
    encoded = hash_password(PASSWORD)

    assert not verify_password("another passphrase", encoded)
    assert not verify_password(PASSWORD.upper(), encoded)


def test_password_whitespace_is_not_trimmed():
    password = f" {PASSWORD} "
    encoded = hash_password(password)

    assert verify_password(password, encoded)
    assert not verify_password(PASSWORD, encoded)


def test_unicode_canonical_equivalence():
    password = "a phrase with café and tea"
    equivalent = "a phrase with cafe\u0301 and tea"

    assert verify_password(equivalent, hash_password(password))


@pytest.mark.parametrize("length", [MIN_PASSWORD_LENGTH, MAX_PASSWORD_LENGTH])
def test_password_length_boundaries(length):
    assert validate_new_password("x" * length) == "x" * length


@pytest.mark.parametrize(
    "password",
    [
        "",
        "x" * (MIN_PASSWORD_LENGTH - 1),
        "x" * (MAX_PASSWORD_LENGTH + 1),
        None,
        123,
        b"not a string",
        "a phrase containing \ud800",
    ],
)
def test_invalid_new_password_is_rejected(password):
    with pytest.raises(ValueError):
        hash_password(password)


@pytest.mark.parametrize("password", [None, "", "x" * 129, b"bytes", "\ud800"])
def test_invalid_login_password_fails_closed(password):
    assert not verify_password(password, hash_password(PASSWORD))


@pytest.mark.parametrize("encoded", [None, "", "not a hash", "$argon2i$invalid"])
def test_malformed_or_unsupported_hash_fails_closed(encoded):
    assert not verify_password(PASSWORD, encoded)
    with pytest.raises(ValueError):
        password_needs_rehash(encoded)


def test_excessive_work_factor_is_rejected_before_verification():
    encoded = hash_password(PASSWORD)
    excessive = encoded.replace("m=32768", "m=999999999")

    assert excessive != encoded
    assert not verify_password(PASSWORD, excessive)
    with pytest.raises(ValueError):
        password_needs_rehash(excessive)


def test_truncated_hash_is_rejected():
    encoded = hash_password(PASSWORD)
    truncated = encoded[:-30]

    assert not verify_password(PASSWORD, truncated)


def test_valid_older_parameters_can_be_upgraded_after_verification():
    older = PasswordHasher(
        time_cost=2,
        memory_cost=19456,
        parallelism=1,
        hash_len=32,
        salt_len=16,
        type=Type.ID,
    ).hash(PASSWORD)

    assert verify_password(PASSWORD, older)
    assert password_needs_rehash(older)
    assert not password_needs_rehash(hash_password(PASSWORD))
