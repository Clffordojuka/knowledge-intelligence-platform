"""Require a policy entry for each API operation in the application contract."""

from app.main import app
from app.security.route_policy import ENDPOINT_POLICIES

HTTP_OPERATIONS = frozenset({
    "get", "head", "post", "put", "patch", "delete", "options", "trace",
})
FRAMEWORK_PATHS = frozenset({
    "/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json",
})


def test_application_openapi_operations_match_explicit_policy_inventory():
    # Use the public OpenAPI operation inventory, not FastAPI's version-specific
    # representation of included routers. Hidden routes still need enforcement.
    actual = {
        (method.upper(), path)
        for path, item in app.openapi()["paths"].items()
        for method in item
        if method in HTTP_OPERATIONS
    }
    expected = {
        key for key in ENDPOINT_POLICIES if key[1] not in FRAMEWORK_PATHS
    }
    assert actual == expected, (
        f"Unclassified operations: {sorted(actual - expected)}; "
        f"Stale policy entries: {sorted(expected - actual)}"
    )
