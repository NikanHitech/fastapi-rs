"""The FastAPI application class powered by the Rust core."""
from __future__ import annotations

import asyncio
import os
import signal
import traceback
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import Any, Callable

from pydantic import TypeAdapter

from . import _core
from .compiled import (
    CompiledRoute,
    _json_fallback,
    body_meta,
    compile_callable,
    parameter_metas,
    parse_placeholders,
)
from .openapi import build_openapi_schema, redoc_html, swagger_ui_html
from .requests import Request
from .responses import (
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
    _JSON_HEADERS,
    dumps_json,
    response_from_raw,
)
from .routing import APIRouter, _wrap_dep


class FastAPI:
    def __init__(
        self,
        *,
        title: str = "FastAPI",
        version: str = "0.1.0",
        description: str = "",
        docs_url: str | None = "/docs",
        redoc_url: str | None = "/redoc",
        openapi_url: str | None = "/openapi.json",
        lifespan: Callable[..., Any] | None = None,
        debug: bool = False,
        **kwargs: Any,
    ) -> None:
        self.title = title
        self.version = version
        self.description = description
        self.docs_url = docs_url
        self.redoc_url = redoc_url
        self.openapi_url = openapi_url
        self.lifespan = lifespan
        self.debug = debug
        self.router = APIRouter()
        self.user_middleware: list[Callable[..., Any]] = []
        self.state = SimpleNamespace()
        self._plans: list[CompiledRoute] = []
        self._routes_for_rust: list[tuple[str, str, int]] = []
        self._executor: ThreadPoolExecutor | None = None
        self._handle: Any = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop_event: asyncio.Event | None = None

    # -- routing surface ----------------------------------------------------
    @property
    def routes(self):
        return self.router.routes

    def get(self, path: str, **kwargs: Any):
        return self.router.get(path, **kwargs)

    def post(self, path: str, **kwargs: Any):
        return self.router.post(path, **kwargs)

    def put(self, path: str, **kwargs: Any):
        return self.router.put(path, **kwargs)

    def delete(self, path: str, **kwargs: Any):
        return self.router.delete(path, **kwargs)

    def patch(self, path: str, **kwargs: Any):
        return self.router.patch(path, **kwargs)

    def head(self, path: str, **kwargs: Any):
        return self.router.head(path, **kwargs)

    def options(self, path: str, **kwargs: Any):
        return self.router.options(path, **kwargs)

    def trace(self, path: str, **kwargs: Any):
        return self.router.trace(path, **kwargs)

    def api_route(self, path: str, **kwargs: Any):
        return self.router.api_route(path, **kwargs)

    def add_api_route(self, path: str, endpoint: Callable[..., Any], **kwargs: Any):
        return self.router.add_api_route(path, endpoint, **kwargs)

    def include_router(self, router: APIRouter, **kwargs: Any) -> None:
        self.router.include_router(router, **kwargs)

    def middleware(self, middleware_type: str):
        if middleware_type != "http":
            raise ValueError("only 'http' middleware is supported in phase 1")
        def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
            self.user_middleware.insert(0, func)
            return func
        return decorator

    # -- compilation --------------------------------------------------------
    def _compile(self) -> None:
        plans: list[CompiledRoute] = []
        routes_for_rust: list[tuple[str, str, int]] = []
        seen: set[tuple[str, str]] = set()
        for idx, r in enumerate(self.router.routes):
            placeholders = parse_placeholders(r.path)
            scope: dict[Any, Any] = {}
            cf = compile_callable(r.endpoint, scope, placeholders, extra_dependencies=r.dependencies)
            adapter: TypeAdapter | None = None
            response_schema: dict[str, Any] | None = None
            if r.response_model is not None:
                adapter = r.response_model if isinstance(r.response_model, TypeAdapter) else TypeAdapter(r.response_model)
                response_schema = adapter.json_schema()
            plan = CompiledRoute(
                route_id=idx,
                method=r.methods[0],
                path=r.path,
                status_code=r.status_code,
                response_adapter=adapter,
                func=cf,
                endpoint=r.endpoint,
                name=r.name,
                summary=r.summary,
                description=r.description,
                tags=list(r.tags),
                include_in_schema=r.include_in_schema,
                parameters_meta=parameter_metas(cf),
                body_meta=body_meta(cf),
                response_schema=response_schema,
            )
            plans.append(plan)
            for m in r.methods:
                key = (m, r.path)
                if key in seen:
                    continue
                seen.add(key)
                routes_for_rust.append((m, r.path, idx))
        self._plans = plans
        self._routes_for_rust = routes_for_rust

    def openapi(self) -> dict[str, Any]:
        if not self._plans and self.router.routes:
            self._compile()
        return build_openapi_schema(self)

    # -- static Rust-served routes (openapi.json / docs / redoc) -----------
    def _build_static_routes(self):
        static: list[tuple[str, str, int, list[tuple[bytes, bytes]], bytes]] = []
        user_paths = {(m, r.path) for r in self.router.routes for m in r.methods}

        def add(method: str, path: str | None, status: int, headers, body: bytes) -> None:
            if not path or (method, path) in user_paths:
                return
            static.append((method, path, status, headers, body))

        if self.openapi_url:
            schema = build_openapi_schema(self)
            add("GET", self.openapi_url, 200, [(b"content-type", b"application/json")], dumps_json(schema))
            if self.docs_url:
                html = swagger_ui_html(self.openapi_url, f"{self.title} - Swagger UI").encode("utf-8")
                add("GET", self.docs_url, 200, [(b"content-type", b"text/html; charset=utf-8")], html)
            if self.redoc_url:
                html = redoc_html(self.openapi_url, f"{self.title} - ReDoc").encode("utf-8")
                add("GET", self.redoc_url, 200, [(b"content-type", b"text/html; charset=utf-8")], html)
        return static

    # -- runtime ------------------------------------------------------------
    async def _dispatch(self, native: Any):
        try:
            return await self._handle_raw(native)
        except Exception:
            traceback.print_exc()
            return (500, _JSON_HEADERS, b'{"detail":"Internal Server Error"}')

    async def _handle_raw(self, native: Any) -> tuple[int, list[tuple[bytes, bytes]], bytes]:
        plan = self._plans[native.route_id]
        mws = self.user_middleware
        if not mws:
            return await plan.invoke(native, self._executor)
        request = Request(native)

        async def core_app(req: Request) -> Response:
            return response_from_raw(await plan.invoke(native, self._executor))

        app = core_app
        for mw in reversed(mws):
            prev = app

            async def app(req: Request, _mw=mw, _prev=prev) -> Response:  # type: ignore[no-redef]
                return await _mw(req, _prev)

        response = await app(request)
        if isinstance(response, Response):
            return response.raw()
        if isinstance(response, tuple):
            return response
        raise TypeError(f"middleware must return a Response, got {type(response).__name__}")

    def run(self, host: str = "127.0.0.1", port: int = 8000, *, log_level: str | None = None) -> None:
        self._compile()
        executor = ThreadPoolExecutor(
            max_workers=min(32, (os.cpu_count() or 1) + 4),
            thread_name_prefix="fastapi-rs",
        )
        self._executor = executor
        routes = self._routes_for_rust
        static = self._build_static_routes()
        lifespan = self.lifespan

        async def _main() -> None:
            loop = asyncio.get_running_loop()
            cm = lifespan(self) if lifespan is not None else None
            if cm is not None:
                await cm.__aenter__()
            handle = None
            try:
                handle = _core.start_server(self._dispatch, loop, routes, static, host, port)
                self._handle = handle
                self._loop = loop
                stop = asyncio.Event()
                self._stop_event = stop
                for sig in (signal.SIGINT, signal.SIGTERM):
                    try:
                        loop.add_signal_handler(sig, stop.set)
                    except (NotImplementedError, RuntimeError, ValueError):
                        pass
                print(f"INFO:     fastapi-rs (Rust core) running on http://{host}:{handle.port}", flush=True)
                await stop.wait()
            finally:
                self._handle = None
                if handle is not None:
                    handle.shutdown()
                for sig in (signal.SIGINT, signal.SIGTERM):
                    try:
                        loop.remove_signal_handler(sig)
                    except Exception:
                        pass
                if cm is not None:
                    try:
                        await cm.__aexit__(None, None, None)
                    except Exception:
                        traceback.print_exc()

        try:
            asyncio.run(_main())
        finally:
            executor.shutdown(wait=False)
            self._executor = None
            self._loop = None
            self._stop_event = None

    def stop(self) -> None:
        loop = self._loop
        ev = self._stop_event
        if loop is None or ev is None:
            return
        try:
            loop.call_soon_threadsafe(ev.set)
        except RuntimeError:
            pass

    @property
    def port(self) -> int | None:
        handle = self._handle
        return handle.port if handle is not None else None
