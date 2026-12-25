"""HTTP middleware helpers (currently CORSMiddleware)."""
from __future__ import annotations

import re
from typing import Any, Callable

from .requests import Request
from .responses import PlainTextResponse, Response


class CORSMiddleware:
    """CORS handling compatible with ``app.add_middleware(CORSMiddleware, ...)``."""

    def __init__(
        self,
        *,
        allow_origins: list[str] | tuple[str, ...] = (),
        allow_methods: list[str] | tuple[str, ...] = ("GET",),
        allow_headers: list[str] | tuple[str, ...] = (),
        allow_credentials: bool = False,
        allow_origin_regex: str | None = None,
        expose_headers: list[str] | tuple[str, ...] = (),
        max_age: int = 600,
    ) -> None:
        self.allow_origins = list(allow_origins)
        self.allow_methods = [m.upper() for m in allow_methods]
        self.allow_headers = [h.lower() for h in allow_headers]
        self.allow_all_headers = "*" in self.allow_headers
        self.allow_all_origins = "*" in self.allow_origins
        self.allow_credentials = allow_credentials
        self.expose_headers = list(expose_headers)
        self.max_age = max_age
        self.allow_origin_regex = re.compile(allow_origin_regex) if allow_origin_regex else None

    def is_allowed_origin(self, origin: str) -> bool:
        if self.allow_all_origins:
            return True
        if origin in self.allow_origins:
            return True
        if self.allow_origin_regex is not None and self.allow_origin_regex.fullmatch(origin):
            return True
        return False

    def _allow_origin_value(self, origin: str) -> str:
        if self.allow_all_origins and not self.allow_credentials:
            return "*"
        return origin

    def _preflight(self, request: Request) -> Response:
        origin = request.headers.get("origin", "")
        if not origin or not self.is_allowed_origin(origin):
            return PlainTextResponse("Disallowed CORS origin", status_code=400)
        req_method = (request.headers.get("access-control-request-method") or "").upper()
        if req_method and not (
            req_method in self.allow_methods or "*" in self.allow_methods
        ):
            return PlainTextResponse("Disallowed CORS method", status_code=400)
        req_headers_raw = request.headers.get("access-control-request-headers")
        allow_headers_value = ""
        if req_headers_raw:
            requested = [h.strip().lower() for h in req_headers_raw.split(",") if h.strip()]
            if self.allow_all_headers:
                allow_headers_value = ", ".join(requested)
            else:
                disallowed = [h for h in requested if h not in self.allow_headers]
                if disallowed:
                    return PlainTextResponse("Disallowed CORS headers", status_code=400)
                allow_headers_value = ", ".join(self.allow_headers)
        headers: dict[str, str] = {
            "access-control-allow-origin": self._allow_origin_value(origin),
            "access-control-allow-methods": ", ".join(self.allow_methods),
            "access-control-max-age": str(self.max_age),
            "vary": "Origin",
        }
        if allow_headers_value:
            headers["access-control-allow-headers"] = allow_headers_value
        if self.allow_credentials:
            headers["access-control-allow-credentials"] = "true"
        return PlainTextResponse("OK", status_code=200, headers=headers)

    def _apply_simple_headers(self, response: Response, origin: str) -> None:
        response.headers["access-control-allow-origin"] = self._allow_origin_value(origin)
        if self.allow_credentials:
            response.headers["access-control-allow-credentials"] = "true"
        if self.expose_headers:
            response.headers["access-control-expose-headers"] = ", ".join(self.expose_headers)
        vary = response.headers.get("vary")
        if vary:
            if "origin" not in [v.strip().lower() for v in vary.split(",")]:
                response.headers["vary"] = vary + ", Origin"
        else:
            response.headers["vary"] = "Origin"

    async def __call__(
        self, request: Request, call_next: Callable[[Request], Any]
    ) -> Response:
        origin = request.headers.get("origin")
        if (
            request.method == "OPTIONS"
            and origin
            and request.headers.get("access-control-request-method")
        ):
            return self._preflight(request)
        response = await call_next(request)
        if origin and self.is_allowed_origin(origin):
            self._apply_simple_headers(response, origin)
        return response
