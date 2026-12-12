import pytest

from app.core.request_context import (
    get_correlation_id,
    reset_correlation_id,
    set_correlation_id,
    validate_correlation_id,
)


@pytest.mark.parametrize(
    "value",
    [
        "request-123",
        "trace.id:456",
        "ABC_789",
    ],
)
def test_validate_correlation_id_accepts_safe_values(value):
    assert validate_correlation_id(value) == value


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "contains spaces",
        "contains/slash",
        "contains\nnewline",
        "x" * 129,
        "unicode-ä",
    ],
)
def test_validate_correlation_id_rejects_unsafe_values(value):
    assert validate_correlation_id(value) is None


def test_correlation_context_can_be_set_and_reset():
    token = set_correlation_id("request-123")

    try:
        assert get_correlation_id() == "request-123"
    finally:
        reset_correlation_id(token)

    assert get_correlation_id() is None


def test_nested_context_restores_previous_value():
    outer_token = set_correlation_id("outer")

    try:
        inner_token = set_correlation_id("inner")
        assert get_correlation_id() == "inner"

        reset_correlation_id(inner_token)
        assert get_correlation_id() == "outer"
    finally:
        reset_correlation_id(outer_token)
