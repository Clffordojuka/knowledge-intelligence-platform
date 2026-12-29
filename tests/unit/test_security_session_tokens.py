"""Regression coverage for opaque session credentials and safe lookup digests."""

import base64
import hashlib
import re

import pytest

from app.security.session_tokens import (
    SESSION_TOKEN_BYTES,
    SESSION_TOKEN_LENGTH,
    digest_session_token,
    generate_session_token,
    is_valid_session_token,
)


def test_token_contains_32_random_bytes():
    token = generate_session_token()

    assert SESSION_TOKEN_BYTES == 32
    assert len(token) == SESSION_TOKEN_LENGTH == 43
    assert len(base64.urlsafe_b64decode(token + "=")) == 32
    assert is_valid_session_token(token)


def test_generated_tokens_are_independent():
    tokens = {generate_session_token() for _ in range(128)}

    assert len(tokens) == 128
    assert len({digest_session_token(token) for token in tokens}) == 128


def test_digest_is_deterministic_and_not_the_raw_token():
    token = generate_session_token()
    digest = digest_session_token(token)

    assert digest == hashlib.sha256(token.encode("ascii")).hexdigest()
    assert digest_session_token(token) == digest
    assert re.fullmatch(r"[a-f0-9]{64}", digest)
    assert token not in digest


@pytest.mark.parametrize(
    "token",
    [
        None,
        42,
        b"a" * 43,
        "",
        "a" * 42,
        "a" * 44,
        "a" * 42 + "=",
        "a" * 42 + "/",
        "a" * 42 + "\n",
        "a" * 42 + "é",
        "a" * 42 + "B",  # Nonzero unused padding bits.
    ],
)
def test_invalid_tokens_fail_closed(token):
    assert not is_valid_session_token(token)
    with pytest.raises(ValueError, match="Invalid session credential"):
        digest_session_token(token)


def test_token_errors_do_not_echo_submitted_value():
    invalid = "synthetic-invalid-credential"
    with pytest.raises(ValueError) as result:
        digest_session_token(invalid)

    assert invalid not in str(result.value)
