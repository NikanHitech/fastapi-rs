# fastapi-rs

[![CI](https://github.com/NikanHitech/fastapi-rs/actions/workflows/ci.yml/badge.svg)](https://github.com/NikanHitech/fastapi-rs/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/fastapi-rs.svg)](https://pypi.org/project/fastapi-rs/)
[![Docs](https://github.com/NikanHitech/fastapi-rs/actions/workflows/docs.yml/badge.svg)](https://nikanhitech.github.io/fastapi-rs/)

**Write FastAPI-style Python. Run on a Rust core.**

📖 **Documentation:** [English](https://nikanhitech.github.io/fastapi-rs/) · [فارسی](https://nikanhitech.github.io/fastapi-rs/fa/)
📦 **PyPI:** [`pip install fastapi-rs`](https://pypi.org/project/fastapi-rs/)

`fastapi-rs` keeps the FastAPI developer experience — decorators, type hints, Pydantic v2 models, `Depends`, `APIRouter`, OpenAPI/Swagger — while moving the HTTP layer, routing, parameter extraction, query parsing and static docs serving into a native Rust engine built on **PyO3 + tokio + hyper + axum**.

```python
from fastapi_rs import FastAPI, BaseModel

app = FastAPI()

class Item(BaseModel):
    name: str
    price: float

@app.get("/ping")
async def ping():
    return {"message": "pong"}

@app.post("/items/{item_id}")
async def create_item(item_id: int, item: Item, q: str | None = None):
    return {"item_id": item_id, "item": item, "q": q}

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8000)
```

## Why

FastAPI is a joy to write, but on hot paths a lot of per-request work happens in Python. `fastapi-rs` moves everything that doesn't need the Python runtime into Rust, and keeps only the handler execution (and dependency injection) on Python's asyncio event loop:

| Layer | Runs in |
| --- | --- |
| TCP accept, HTTP/1.1 & HTTP/2, keep-alive | Rust (tokio + hyper + axum) |
| Routing, path parameters, 404 / 405 responses | Rust |
| Query / form parsing and percent-decoding | Rust |
| Request validation | Pydantic v2 / pydantic-core (Rust) |
| JSON parsing & serialization | pydantic-core (Rust) |
| `/openapi.json`, `/docs`, `/redoc` | Generated at startup, served statically from Rust |
| Endpoint handlers, `Depends` | Python asyncio (sync handlers run in a thread pool) |

Each request crosses into Python **once** through a small PyO3 bridge (tokio task → asyncio coroutine → oneshot channel back to Rust).

## Benchmarks

Apple M4 Pro, macOS, release build. Aggregate throughput of 4 parallel `ab -k -n 15000 -c 25` processes (100 concurrent keep-alive connections):

| Server | `GET /ping` |
| --- | --- |
| fastapi-rs — 1 worker | ~40,200 req/s |
| fastapi-rs — 2 workers | ~60,500 req/s |
| fastapi-rs — 4 workers | ~78,300 req/s |
| FastAPI + uvicorn (1 worker) | ~9,200 req/s |

Single `ab -k -n 30000 -c 100`: fastapi-rs ~40,000 vs FastAPI + uvicorn ~9,200 req/s on `GET /ping`; ~39,900 vs ~7,900 on `GET /items/5?q=x`.

`ab` is single-threaded, so single-client absolute numbers are client-bound; see [`bench/README.md`](https://github.com/NikanHitech/fastapi-rs/blob/main/bench/README.md).

## Features (phase 1 — MVP)

- `FastAPI`, `APIRouter` (`prefix`, `tags`, `dependencies`), `include_router`
- `@app.get/post/put/delete/patch/head/options/trace`, `add_api_route`, `api_route`
- Path / query / header / body parameters — both `Annotated[T, Query(...)]` and default-marker styles
- `Form`, `File`, `UploadFile` (single/multiple/optional files, `bytes` file params) and `Cookie` parameters
- Pydantic v2 models, constraints (`gt`, `min_length`, `pattern`, …), `Body(embed=True)`, multiple body params
- `Depends` (sync, async, sync/async generators with teardown, per-request caching, `use_cache=False`)
- FastAPI-style 422 validation errors and `HTTPException`
- `Response`, `JSONResponse`, `PlainTextResponse`, `HTMLResponse`, `RedirectResponse`, `StreamingResponse`, `status`
- `Request` with headers, query params (`getlist`), cookies, client, URL, body/json, state
- `@app.middleware("http")`
- `CORSMiddleware` via `app.add_middleware(...)` (including real preflight handling), `StaticFiles` via `app.mount(...)`, and custom `@app.exception_handler(...)` (exception classes, `RequestValidationError`, HTTP status codes) + `BackgroundTasks`
- OpenAPI: parameters declared in `Depends` dependencies, `responses={...}` and `response_description` route options
- `lifespan` startup/shutdown
- Automatic OpenAPI 3.1 schema + Swagger UI + ReDoc
- Sync endpoints/dependencies executed in a thread pool; async ones on the event loop
- Graceful shutdown on `SIGINT` / `SIGTERM`, `app.stop()`, `port=0` support
- Multi-worker mode: `app.run(..., workers=N)` — pre-fork shared listening socket (Linux/macOS)
- WebSockets: `@app.websocket(path)`, `WebSocket` (`accept`, `receive_text/bytes/json`, `send_text/bytes/json`, `close`, `iter_*`), `WebSocketDisconnect`, path/query/header params + `Depends` (sync/async/generators)

### Roadmap

- [x] Multi-worker mode (pre-fork shared listener)
- [x] WebSockets
- [x] Streaming responses / SSE
- [x] File uploads (`Form`, `File`), `UploadFile`
- [x] Custom `exception_handler`, `BackgroundTasks`
- [x] Static files (`StaticFiles`, `app.mount(...)`)
- [ ] TLS (rustls)
- [ ] Further hot-path optimizations and a proper load-test suite (wrk/oha)

## Ecosystem

- **[nikan-orm](https://github.com/NikanHitech/nikan-orm)** — async Python ORM with a Rust core
  (PyO3 + sqlx). Separate package, designed as the database layer for fastapi-rs.

```python
from contextlib import asynccontextmanager
from typing import Annotated

from pydantic import BaseModel
from fastapi_rs import Depends, FastAPI
from nikan_orm import Database, Field, Model

class User(Model):
    __tablename__ = "users"
    id: int | None = Field(default=None, primary_key=True, autoincrement=True)
    name: str
    email: str = Field(unique=True)

class UserIn(BaseModel):
    name: str
    email: str

db = Database("sqlite://app.db")

@asynccontextmanager
async def lifespan(app):
    async with db.lifespan(app):
        await User.create_table(db)
        yield

app = FastAPI(lifespan=lifespan)

async def get_db():
    yield db

DB = Annotated[Database, Depends(get_db)]

@app.post("/users", response_model=User)
async def create_user(payload: UserIn, db: DB):
    return await User.create(db, **payload.model_dump())

@app.get("/users", response_model=list[User])
async def list_users(db: DB):
    return await User.all(db)
```

## WebSockets

```python
from fastapi_rs import FastAPI, WebSocket, WebSocketDisconnect

app = FastAPI()

@app.websocket("/ws/{room}")
async def ws_endpoint(websocket: WebSocket, room: str, user: str = "guest"):
    await websocket.accept()
    await websocket.send_json({"room": room, "user": user})
    try:
        while True:
            text = await websocket.receive_text()
            await websocket.send_text(f"[{room}] {user}: {text}")
    except WebSocketDisconnect:
        pass
```

- Framing, ping/pong and close handshake are handled by the Rust core (axum WebSocket over tokio); inbound frames cross to Python through a callback scheduled on the asyncio loop, outbound frames go through an unbounded tokio channel.
- Query/path/header params and `Depends` are compiled at startup just like HTTP routes; a dependency can also request the `WebSocket` object. Validation failure closes with code `1008`.
- The handshake is auto-accepted by the Rust core before the Python handler runs; `await websocket.accept()` is kept for FastAPI compatibility (subprotocol negotiation and pre-accept rejection are not yet implemented).
- Works under multi-worker mode as well.

## Streaming & SSE

`StreamingResponse` sends the body incrementally as your generator yields chunks:

```python
import asyncio
from fastapi_rs import FastAPI, StreamingResponse

app = FastAPI()

@app.get("/events")
async def events():
    async def gen():
        for i in range(10):
            yield f'data: {{"tick": {i}}}\n\n'
            await asyncio.sleep(1)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"cache-control": "no-cache", "x-accel-buffering": "no"},
    )
```

- `content` can be any async iterable or sync iterable of `str` / `bytes`.
- Headers are flushed immediately; HTTP/1.1 uses chunked encoding, HTTP/2 uses DATA frames.
- Client disconnects close the generator; `yield` dependency teardown runs after the stream ends.
- See the [Streaming & SSE docs](https://nikanhitech.github.io/fastapi-rs/guide/streaming/) for details.

## Multi-worker mode

```python
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, workers=4)
```

- The parent binds **one** listening socket (`_core.bind_socket`) and forks `N` workers; each worker clones the inherited fd and accepts from the same kernel queue (pre-fork model, like gunicorn/uvicorn).
- Every worker has its own asyncio event loop, Rust tokio runtime and sync thread pool, so Python handlers and Rust I/O use multiple CPU cores.
- `SIGINT` / `SIGTERM` are forwarded to workers and every worker shuts down gracefully (Rust server → lifespan).
- `port=0` picks a free port in the parent and prints the real bound port.
- Requires `fork` (Linux/macOS). `lifespan` runs per worker and in-memory state is **not** shared between workers — use Redis/DB like any multi-process setup.

## Install

```bash
pip install fastapi-rs
```

That's it — no Rust toolchain required. `fastapi-rs` ships prebuilt
`cp311-abi3` wheels for CPython 3.11+ on Linux (x86_64, aarch64), macOS
(x86_64, arm64) and Windows (x86_64). The only runtime dependency is
`pydantic>=2.7`, installed automatically.

```bash
python -c "import fastapi_rs; print(fastapi_rs.__version__)"
```

On platforms without a wheel, pip falls back to the source distribution and
compiles the Rust extension (requires [rustup](https://rustup.rs)).

## Build from source

Requirements: Python ≥ 3.11, Rust toolchain, [maturin](https://maturin.rs).

```bash
git clone https://github.com/NikanHitech/fastapi-rs.git
cd fastapi-rs

python -m venv .venv && source .venv/bin/activate
pip install maturin "pydantic>=2.7" pytest httpx websockets
maturin develop --release       # builds the Rust extension into the venv
pytest tests -q
python examples/basic.py        # demo app on http://127.0.0.1:8015/docs
```

> If `static.crates.io` is unreachable on your network, add a crates.io mirror in
> `.cargo/config.toml` (this file is intentionally git-ignored).

See [`RELEASING.md`](https://github.com/NikanHitech/fastapi-rs/blob/main/RELEASING.md) for how new versions are published to PyPI.

## Project layout

```
fastapi-rs/
├── src/lib.rs                  # Rust core: server, router, async bridge, native request
├── python/fastapi_rs/          # Python surface (FastAPI-compatible)
│   ├── applications.py         # FastAPI class, run loop, middleware, dispatch
│   ├── routing.py              # APIRouter, RouteDef
│   ├── compiled.py             # startup compilation of endpoints/dependencies
│   ├── params.py               # Query/Path/Body/Header/Depends
│   ├── requests.py             # lightweight Request wrapper
│   ├── responses.py            # Response classes (pydantic-core JSON)
│   ├── openapi.py              # OpenAPI 3.1 + Swagger UI + ReDoc
│   └── ...
├── tests/                      # pytest suite (HTTP integration tests)
├── examples/basic.py
├── bench/                      # benchmark apps + notes
├── RELEASING.md                # how releases are published to PyPI
└── .github/workflows/
    ├── ci.yml
    ├── docs.yml
    └── publish.yml             # wheels + sdist → PyPI (Trusted Publishing)
```

## License

MIT © [NikanHitech](https://github.com/NikanHitech)
