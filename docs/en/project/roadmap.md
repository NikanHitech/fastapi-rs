# Roadmap

## Features (phase 1 — MVP)

- [x] `FastAPI`, `APIRouter` (`prefix`, `tags`, `dependencies`), `include_router`
- [x] `@app.get/post/put/delete/patch/head/options/trace`, `add_api_route`, `api_route`
- [x] Path / query / header / body parameters — both `Annotated[T, Query(...)]` and
      default-marker styles
- [x] `Form`, `File`, `UploadFile` (single/multiple/optional files, `bytes` file params)
      and `Cookie` parameters
- [x] Pydantic v2 models, constraints (`gt`, `min_length`, `pattern`, …),
      `Body(embed=True)`, multiple body params
- [x] `Depends` (sync, async, sync/async generators with teardown, per-request caching,
      `use_cache=False`)
- [x] FastAPI-style `422` validation errors and `HTTPException`
- [x] `Response`, `JSONResponse`, `PlainTextResponse`, `HTMLResponse`,
      `RedirectResponse`, `StreamingResponse`, `status`
- [x] `Request` with headers, query params (`getlist`), cookies, client, URL, body/json,
      state
- [x] `StaticFiles` via `app.mount("/static", StaticFiles(...))`, `CORSMiddleware` via
      `app.add_middleware(...)` (real preflight interception before routing)
- [x] `@app.middleware("http")`
- [x] Custom `@app.exception_handler(...)` (exception classes, `RequestValidationError`,
      HTTP status codes) and `BackgroundTasks`
- [x] `lifespan` startup/shutdown
- [x] Automatic OpenAPI 3.1 schema + Swagger UI + ReDoc
- [x] Sync endpoints/dependencies executed in a thread pool; async ones on the event loop
- [x] Graceful shutdown on `SIGINT` / `SIGTERM`, `app.stop()`, `port=0` support
- [x] Multi-worker mode: `app.run(..., workers=N)` — pre-fork shared listening socket
      (Linux/macOS)
- [x] WebSockets: `@app.websocket(path)`, `WebSocket` (`accept`, `receive_*`, `send_*`,
      `close`, `iter_*`), `WebSocketDisconnect`, path/query/header params + `Depends`

## Roadmap

- [x] Multi-worker mode (pre-fork shared listener)
- [x] WebSockets
- [x] Streaming responses / SSE
- [x] File uploads (`Form`, `File`), `UploadFile`
- [x] Custom `exception_handler`, `BackgroundTasks`
- [x] Static files (`StaticFiles`, `app.mount(...)`) and `CORSMiddleware`
- [ ] TLS (rustls)
- [ ] Further hot-path optimizations and a proper load-test suite (wrk/oha)

## Releases

### Unreleased

- `StreamingResponse`: chunked/streamed responses from async or sync iterables, SSE-ready,
  with client-disconnect cancellation and dependency teardown after the stream ends
- `Form`, `File`, `UploadFile`, `Cookie`: urlencoded and multipart parsing, Pydantic
  validation of form fields, in-memory uploads with single/multiple/optional/bytes
  variants, and OpenAPI form/multipart/cookie documentation
- Custom exception handlers (`@app.exception_handler` for exception classes, HTTP status
  codes and `RequestValidationError`) and `BackgroundTasks` (sync/async tasks run after
  the response or stream, before dependency teardown)
- `StaticFiles` via `app.mount(...)` (safe path resolution, MIME types, `html=True`) and
  `CORSMiddleware` via `app.add_middleware(...)` with real preflight interception in the
  Rust router; OpenAPI now includes parameters declared in dependencies, plus
  `responses=` and `response_description` route options

### v0.2.0 — PyPI release

- Published on PyPI: `pip install fastapi-rs` with prebuilt wheels for Linux, macOS and Windows
- WebSocket support with Rust/axum framing, parameters, dependencies and validation
- Multi-worker mode with pre-fork shared listener, signal forwarding and `port=0`
- Benchmarks: 1 → 2 → 4 workers scale ~40.2k → ~60.5k → ~78.3k req/s on `GET /ping`

### v0.1.0 — first public release (phase 1 MVP)

- Rust core (PyO3 + tokio + hyper + axum) with routing, query parsing, graceful shutdown
- FastAPI-compatible Python API, Pydantic v2 validation, `Depends`, `APIRouter`
- OpenAPI 3.1 + Swagger UI + ReDoc served from the Rust core
- pytest integration suite and GitHub Actions CI

See the full [CHANGELOG](https://github.com/NikanHitech/fastapi-rs/blob/main/CHANGELOG.md)
for details.
