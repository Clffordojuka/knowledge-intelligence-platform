"""Fail-closed composition and HTTP cache boundary for the production API."""

from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.security.request_authorization import AuthorizedAPIRoute


def register_guarded_router(app: FastAPI, source: APIRouter) -> None:
    """Register flat source operations with the mandatory authorization class.

    Source routers are also used by isolated handler-contract tests. Only
    authorized copies are mounted in the production application. Do not mount
    nested routers, raw Starlette routes, or WebSockets through this function.
    """
    if any(type(route) is not APIRoute for route in source.routes):
        raise RuntimeError("Unsupported application route registration.")
    for route in source.routes:
        app.router.add_api_route(
            route.path,
            route.endpoint,
            response_model=route.response_model,
            status_code=route.status_code,
            tags=route.tags,
            dependencies=route.dependencies,
            summary=route.summary,
            description=route.description,
            response_description=route.response_description,
            responses=route.responses,
            deprecated=route.deprecated,
            methods=route.methods,
            operation_id=route.operation_id,
            response_model_include=route.response_model_include,
            response_model_exclude=route.response_model_exclude,
            response_model_by_alias=route.response_model_by_alias,
            response_model_exclude_unset=route.response_model_exclude_unset,
            response_model_exclude_defaults=route.response_model_exclude_defaults,
            response_model_exclude_none=route.response_model_exclude_none,
            include_in_schema=route.include_in_schema,
            response_class=route.response_class,
            name=route.name,
            callbacks=route.callbacks,
            openapi_extra=route.openapi_extra,
            generate_unique_id_function=route.generate_unique_id_function,
            route_class_override=AuthorizedAPIRoute,
        )


def guarded_route_inventory(app: FastAPI) -> frozenset[tuple[str, str]]:
    """Require every registered route, including hidden ones, to be guarded."""
    operations = set()
    for route in app.router.routes:
        # Exact type: do not implicitly trust a subclass overriding the guard.
        if type(route) is not AuthorizedAPIRoute:
            raise RuntimeError("Unguarded application route.")
        for method in route.methods:
            key = (method, route.path)
            if key in operations:
                raise RuntimeError("Duplicate application operation.")
            operations.add(key)
    return frozenset(operations)


class ApplicationBoundaryMiddleware:
    """Reject unsafe route composition and disable HTTP response caching.

    The per-route guard runs before handler dependencies or body parsing.
    Verify the registry on each request so a forgotten raw/hidden route or
    future router mount cannot accidentally bypass those checks.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        try:
            guarded_route_inventory(scope["app"])
        except RuntimeError:
            response = JSONResponse(
                {"detail": "Application routing temporarily unavailable."},
                status_code=503,
                headers={"Cache-Control": "no-store"},
            )
            await response(scope, receive, send)
            return

        async def send_no_store(message):
            if message["type"] == "http.response.start":
                headers = [
                    (key, value)
                    for key, value in message.get("headers", [])
                    if key.lower() != b"cache-control"
                ]
                headers.append((b"cache-control", b"no-store"))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_no_store)
