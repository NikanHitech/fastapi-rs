# Changelog

## [Unreleased]

### Added
- Streaming responses: `StreamingResponse` streams chunks from an async or sync iterable
  as they are produced (SSE, NDJSON, large downloads). The Rust core bridges a tokio
  unbounded channel to an axum streaming body; headers are sent immediately, client
  disconnects close the Python generator, and `yield` dependency teardown runs after the
  stream finishes. Tests cover incremental delivery, sync iterables, SSE headers and
  middleware.
- File uploads and forms: `Form(...)`, `File(...)`, `UploadFile` and `Cookie(...)`.
  `application/x-www-form-urlencoded` and `multipart/form-data` bodies are parsed, form
  fields are validated by Pydantic (including lists and scalars), `UploadFile` supports
  single/multiple/optional files and `bytes` file parameters, cookies are read via
  `Cookie(...)`, and OpenAPI documents form/multipart request bodies (binary format) and
  cookie parameters. Tests cover URL-encoded forms, multipart uploads, multiple files,
  optional uploads, cookies and OpenAPI output.
- Custom exception handlers: `@app.exception_handler(ExcClass)` and status-code handlers
  for `HTTPException`, overriding `HTTPException` / `RequestValidationError` responses;
  sync or async handlers that return a `Response` and pass through middleware.
- `BackgroundTasks`: inject into handlers/dependencies and `add_task(func, *args,
  **kwargs)`; sync tasks run in the thread pool, async tasks are awaited, tasks run in
  order after the response (or after a streaming response finishes) and before `yield`
  dependency teardown.
- Static files and CORS: `StaticFiles` mounted with `app.mount("/static", StaticFiles(
  directory=..., html=...))` (safe path resolution, MIME types, off-loop reads) and
  `CORSMiddleware` registered with `app.add_middleware(...)`; the Rust router dispatches
  CORS preflight `OPTIONS` requests to Python middleware before method matching.
- OpenAPI improvements: parameters declared inside `Depends` dependencies are included in
  operations, and routes accept `responses={...}` (raw dicts, `{"model": Model}` or
  Pydantic types) plus `response_description`.

## [0.2.0] - 2026-12-25

First release on PyPI: `pip install fastapi-rs`.
### Added
- PyPI packaging and release automation: `publish.yml` workflow runs the tests,
  builds `cp311-abi3` wheels (Linux x86_64/aarch64 manylinux, macOS x86_64/arm64,
  Windows x86_64) and an sdist, runs `twine check`, and publishes to PyPI via
  Trusted Publishing on `v*` tags. Complete metadata (license, classifiers,
  project URLs, keywords), `abi3-py311` PyO3 feature, `RELEASING.md`, and
  pip-install instructions in README and docs (English + Persian).
- WebSocket support: `@app.websocket(path)`, `APIRouter.websocket`,
  `add_api_websocket_route`, `WebSocket` (`accept`, `receive`, `receive_text`,
  `receive_bytes`, `receive_json`, `send_text`, `send_bytes`, `send_json`,
  `close`, `ping`, `iter_text/bytes/json`), `WebSocketDisconnect`.
  Rust core handles framing/ping-pong/close via axum WebSocket and bridges
  frames to Python on the asyncio loop; path/query/header params and `Depends`
  work in WebSocket handlers and validation errors close with code 1008.
- Tests: WebSocket echo/json/binary, dependency + validation close, custom
  close code/reason, router prefix, HTTP-on-WS-path rejection, WS under workers.
- Multi-worker mode: `app.run(..., workers=N)` using a pre-fork shared listening
  socket. The parent binds once (`_core.bind_socket`) and forked workers clone
  the inherited fd, each with its own asyncio loop, Rust tokio runtime and
  thread pool. Signals are forwarded for graceful shutdown; `port=0` is
  resolved by the parent. Linux/macOS (`fork`).
- Rust: `BoundListener` / `bind_socket` PyO3 API, optional shared `listener`
  argument for `start_server`, socket2-backed `SO_REUSEPORT` bind option.
- Tests: multi-worker request distribution, `port=0`, graceful shutdown.
- Benchmarks: 1 → 2 → 4 workers scale ~40.2k → ~60.5k → ~78.3k req/s on
  `GET /ping` (4 parallel `ab` clients, M4 Pro).

## [0.1.0] - 2026-12-25

First public release — Phase 1 MVP.

### Added
- Rust core (PyO3 + tokio + hyper + axum): HTTP/1.1 & HTTP/2, keep-alive,
  routing, path/query parsing, 404/405 responses, graceful shutdown.
- FastAPI-style Python API: `FastAPI`, `APIRouter`, `include_router`,
  route decorators (`get/post/put/delete/patch/head/options/trace`),
  `add_api_route`, `api_route`.
- Path/query/header/body parameters (`Annotated` and default-marker styles),
  Pydantic v2 models and constraints, `Body(embed=True)`, multiple body params.
- `Depends` (sync, async, sync/async generators with teardown, per-request
  cache, `use_cache=False`) and router/route-level `dependencies=`.
- `HTTPException`, FastAPI-style 422 validation errors.
- `Response`, `JSONResponse`, `PlainTextResponse`, `HTMLResponse`,
  `RedirectResponse`, `status`.
- `Request` wrapper (headers, query params with `getlist`, cookies, client,
  URL, body/json, state).
- `@app.middleware("http")` and `lifespan` startup/shutdown.
- OpenAPI 3.1 schema generation with model hoisting, Swagger UI (`/docs`),
  ReDoc (`/redoc`), served statically from the Rust core.
- Sync endpoints/dependencies run in a thread pool; async ones on asyncio.
- pytest integration suite (19 tests) and GitHub Actions CI.
- Benchmarks: ~40,000 req/s (`GET /ping`) vs ~9,200 req/s FastAPI + uvicorn
  with `ab -k -n 30000 -c 100` on Apple M4 Pro.

[0.2.0]: https://github.com/NikanHitech/fastapi-rs/releases/tag/v0.2.0
[0.1.0]: https://github.com/NikanHitech/fastapi-rs/releases/tag/v0.1.0
