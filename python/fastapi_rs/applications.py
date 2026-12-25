"""The FastAPI application class powered by the Rust core."""
from __future__ import annotations

import asyncio
import multiprocessing
import os
import signal
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import Any, Callable

from pydantic import TypeAdapter

from . import _core
from .compiled import (
    CompiledRoute,
    CompiledWsRoute,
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
        self._exception_handlers: dict[Any, Any] = {}
        self.state = SimpleNamespace()
        self._plans: list[CompiledRoute] = []
        self._routes_for_rust: list[tuple[str, str, int]] = []
        self._ws_plans: list[CompiledWsRoute] = []
        self._ws_routes_for_rust: list[tuple[str, int]] = []
        self._executor: ThreadPoolExecutor | None = None
        self._handle: Any = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop_event: asyncio.Event | None = None
        self._mp_stop_event: threading.Event | None = None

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

    def websocket(self, path: str, **kwargs: Any):
        return self.router.websocket(path, **kwargs)

    def add_api_websocket_route(self, path: str, endpoint: Callable[..., Any], **kwargs: Any):
        return self.router.add_api_websocket_route(path, endpoint, **kwargs)

    def include_router(self, router: APIRouter, **kwargs: Any) -> None:
        self.router.include_router(router, **kwargs)

    def middleware(self, middleware_type: str):
        if middleware_type != "http":
            raise ValueError("only 'http' middleware is supported in phase 1")
        def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
            self.user_middleware.insert(0, func)
            return func
        return decorator

    def add_middleware(self, middleware_class: Any, **options: Any) -> None:
        """Add a class-based middleware such as ``CORSMiddleware``."""
        instance = middleware_class(**options)

        async def mw(request: Request, call_next: Callable[..., Any]) -> Response:
            return await instance(request, call_next)

        self.user_middleware.insert(0, mw)

    def mount(self, path: str, app: Any, name: str | None = None) -> None:
        """Mount a ``StaticFiles`` directory at ``path``."""
        from .staticfiles import StaticFiles

        if not isinstance(app, StaticFiles):
            raise TypeError("mount() currently supports StaticFiles instances only")
        files = app
        prefix = path.rstrip("/") or ""

        async def static_handler(path: str = "") -> Response:
            return await files.get_response(path)

        if prefix:
            self.router.add_api_route(
                prefix + "/{path:path}",
                static_handler,
                methods=["GET"],
                include_in_schema=False,
                name=name or "static",
            )
            self.router.add_api_route(
                prefix,
                static_handler,
                methods=["GET"],
                include_in_schema=False,
                name=name or "static",
            )
        else:
            self.router.add_api_route(
                "/{path:path}",
                static_handler,
                methods=["GET"],
                include_in_schema=False,
                name=name or "static",
            )

    # -- exception handlers -------------------------------------------------
    def add_exception_handler(self, exc_class: Any, handler: Callable[..., Any]) -> None:
        """Register a handler for an exception class (or HTTP status code)."""
        self._exception_handlers[exc_class] = handler

    def exception_handler(self, exc_class: Any):
        """Decorator form of :meth:`add_exception_handler`."""

        def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
            self.add_exception_handler(exc_class, func)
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
                responses=r.responses,
                response_description=r.response_description,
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

        ws_plans: list[CompiledWsRoute] = []
        ws_routes_for_rust: list[tuple[str, int]] = []
        for ws_idx, wr in enumerate(self.router.ws_routes):
            placeholders = parse_placeholders(wr.path)
            scope = {}
            cf = compile_callable(
                wr.endpoint,
                scope,
                placeholders,
                extra_dependencies=wr.dependencies,
                websocket=True,
            )
            if cf.kind != "async":
                raise TypeError(
                    f"WebSocket endpoint '{cf.name}' must be an async function"
                )
            ws_plans.append(CompiledWsRoute(ws_idx, wr.path, cf, wr.endpoint, wr.name))
            ws_routes_for_rust.append((wr.path, ws_idx))
        self._ws_plans = ws_plans
        self._ws_routes_for_rust = ws_routes_for_rust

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
            if native.route_id == 0xFFFFFFFF:
                return await self._dispatch_options(native)
            return await self._handle_raw(native)
        except Exception:
            traceback.print_exc()
            return (500, _JSON_HEADERS, b'{"detail":"Internal Server Error"}')

    async def _dispatch_options(self, native: Any) -> tuple[int, list[tuple[bytes, bytes]], bytes]:
        request = Request(native)

        async def core_app(req: Request) -> Response:
            return JSONResponse({"detail": "Method Not Allowed"}, status_code=405)

        mws = self.user_middleware
        if not mws:
            response = await core_app(request)
            return response.raw()
        app: Callable[..., Any] = core_app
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

    async def _handle_raw(self, native: Any) -> tuple[int, list[tuple[bytes, bytes]], bytes]:
        plan = self._plans[native.route_id]
        mws = self.user_middleware
        if not mws:
            return await plan.invoke(native, self._executor, self._exception_handlers)
        request = Request(native)

        async def core_app(req: Request) -> Response:
            return response_from_raw(
                await plan.invoke(native, self._executor, self._exception_handlers)
            )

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

    async def _dispatch_ws(self, native_req: Any, native_ws: Any) -> None:
        try:
            plan = self._ws_plans[native_req.route_id]
            await plan.invoke(native_req, native_ws, self._executor)
        except Exception:
            traceback.print_exc()

    async def _serve(
        self,
        routes: list[tuple[str, str, int]],
        ws_routes: list[tuple[str, int]],
        static: list[tuple[str, str, int, list[tuple[bytes, bytes]], bytes]],
        host: str,
        port: int,
        *,
        listener: Any = None,
        message_prefix: str | None = None,
    ) -> None:
        loop = asyncio.get_running_loop()
        lifespan = self.lifespan
        cm = lifespan(self) if lifespan is not None else None
        if cm is not None:
            await cm.__aenter__()
        handle = None
        try:
            handle = _core.start_server(
                self._dispatch,
                loop,
                routes,
                static,
                host,
                port,
                False,
                listener,
                self._dispatch_ws,
                ws_routes,
            )
            self._handle = handle
            self._loop = loop
            stop = asyncio.Event()
            self._stop_event = stop
            for sig in (signal.SIGINT, signal.SIGTERM):
                try:
                    loop.add_signal_handler(sig, stop.set)
                except (NotImplementedError, RuntimeError, ValueError):
                    pass
            if message_prefix:
                print(f"{message_prefix}{handle.port}", flush=True)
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
            self._loop = None
            self._stop_event = None

    def run(
        self,
        host: str = "127.0.0.1",
        port: int = 8000,
        *,
        log_level: str | None = None,
        workers: int = 1,
    ) -> None:
        workers = int(workers or 1)
        if workers < 1:
            raise ValueError("workers must be >= 1")
        if workers == 1:
            self._run_single(host, port)
        else:
            self._run_multi(host, port, workers)

    def _run_single(self, host: str, port: int) -> None:
        self._compile()
        executor = ThreadPoolExecutor(
            max_workers=min(32, (os.cpu_count() or 1) + 4),
            thread_name_prefix="fastapi-rs",
        )
        self._executor = executor
        routes = self._routes_for_rust
        ws_routes = self._ws_routes_for_rust
        static = self._build_static_routes()
        message_prefix = f"INFO:     fastapi-rs (Rust core) running on http://{host}:"
        try:
            asyncio.run(
                self._serve(
                    routes,
                    ws_routes,
                    static,
                    host,
                    port,
                    message_prefix=message_prefix,
                )
            )
        finally:
            executor.shutdown(wait=False)
            self._executor = None
            self._loop = None
            self._stop_event = None

    def _run_multi(self, host: str, port: int, workers: int) -> None:
        if "fork" not in multiprocessing.get_all_start_methods():
            raise RuntimeError(
                "workers > 1 requires the 'fork' start method (Linux/macOS)"
            )
        self._compile()
        routes = self._routes_for_rust
        ws_routes = self._ws_routes_for_rust
        static = self._build_static_routes()
        # Bind once in the parent; forked workers inherit/clone this fd and all
        # accept from the same kernel queue (pre-fork model, works on macOS & Linux).
        bound = _core.bind_socket(host, int(port))
        port = bound.port

        ctx = multiprocessing.get_context("fork")
        stop_event = threading.Event()
        self._mp_stop_event = stop_event
        procs: list[Any] = []
        previous_handlers: dict[int, Any] = {}

        def _on_signal(signum: int, frame: Any) -> None:
            stop_event.set()

        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                previous_handlers[sig] = signal.getsignal(sig)
                signal.signal(sig, _on_signal)
            except (ValueError, OSError):
                pass

        unexpected_code: int | None = None
        try:
            for i in range(workers):
                p = ctx.Process(
                    target=_worker_entry,
                    args=(self, routes, ws_routes, static, host, port, i, bound),
                    name=f"fastapi-rs-worker-{i}",
                )
                p.start()
                procs.append(p)
            print(
                f"INFO:     fastapi-rs (Rust core) running with {workers} workers on http://{host}:{port}",
                flush=True,
            )

            while not stop_event.is_set():
                exited = [p for p in procs if p.exitcode is not None]
                if exited:
                    unexpected_code = exited[0].exitcode or 1
                    print(
                        f"ERROR:    worker {exited[0].name} exited unexpectedly with code {unexpected_code}",
                        flush=True,
                    )
                    break
                stop_event.wait(0.2)

            for p in procs:
                if p.is_alive() and p.pid is not None:
                    try:
                        os.kill(p.pid, signal.SIGTERM)
                    except (ProcessLookupError, PermissionError):
                        pass
            deadline = time.time() + 10.0
            for p in procs:
                p.join(timeout=max(0.0, deadline - time.time()))
            for p in procs:
                if p.is_alive():
                    p.terminate()
                    p.join(timeout=1.0)
                if p.is_alive():
                    p.kill()
                    p.join(timeout=1.0)
        finally:
            self._mp_stop_event = None
            for sig, handler in previous_handlers.items():
                try:
                    signal.signal(sig, handler)
                except Exception:
                    pass
            for p in procs:
                if p.is_alive():
                    try:
                        p.kill()
                    except Exception:
                        pass
        if unexpected_code is not None:
            raise RuntimeError(f"a worker exited unexpectedly with code {unexpected_code}")

    def stop(self) -> None:
        loop = self._loop
        ev = self._stop_event
        if loop is not None and ev is not None:
            try:
                loop.call_soon_threadsafe(ev.set)
            except RuntimeError:
                pass
        mp_ev = self._mp_stop_event
        if mp_ev is not None:
            mp_ev.set()

    @property
    def port(self) -> int | None:
        handle = self._handle
        return handle.port if handle is not None else None


def _worker_entry(
    app: FastAPI,
    routes: list[tuple[str, str, int]],
    ws_routes: list[tuple[str, int]],
    static: list[tuple[str, str, int, list[tuple[bytes, bytes]], bytes]],
    host: str,
    port: int,
    worker_index: int,
    bound: Any,
) -> None:
    """Runs inside each forked worker process: own asyncio loop + Rust runtime."""
    app._handle = None
    app._loop = None
    app._stop_event = None
    executor = ThreadPoolExecutor(
        max_workers=min(32, (os.cpu_count() or 1) + 4),
        thread_name_prefix=f"fastapi-rs-w{worker_index}",
    )
    app._executor = executor
    try:
        asyncio.run(
            app._serve(
                routes,
                ws_routes,
                static,
                host,
                port,
                listener=bound,
                message_prefix=None,
            )
        )
    except KeyboardInterrupt:
        pass
    finally:
        executor.shutdown(wait=False)
        app._executor = None
