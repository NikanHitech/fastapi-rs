# Changelog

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

[0.1.0]: https://github.com/NikanHitech/fastapi-rs/releases/tag/v0.1.0
