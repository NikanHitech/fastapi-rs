---
hide:
  - navigation
  - toc
---

# fastapi-rs

**Write FastAPI-style Python. Run on a Rust core.**

`fastapi-rs` keeps the FastAPI developer experience — decorators, type hints, Pydantic v2
models, `Depends`, `APIRouter`, OpenAPI/Swagger — while moving the HTTP layer, routing,
parameter extraction, query parsing and static docs serving into a native Rust engine
built on **PyO3 + tokio + hyper + axum**.

[Quick start](getting-started/quickstart.md){ .md-button .md-button--primary }
[Installation](getting-started/installation.md){ .md-button }
[GitHub](https://github.com/NikanHitech/fastapi-rs){ .md-button }

## A taste of fastapi-rs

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

## Why fastapi-rs?

FastAPI is a joy to write, but on hot paths a lot of per-request work happens in Python.
`fastapi-rs` moves everything that doesn't need the Python runtime into Rust, and keeps
only handler execution (and dependency injection) on Python's asyncio event loop:

| Layer | Runs in |
| --- | --- |
| TCP accept, HTTP/1.1 & HTTP/2, keep-alive | Rust (tokio + hyper + axum) |
| Routing, path parameters, 404 / 405 responses | Rust |
| Query / form parsing and percent-decoding | Rust |
| Request validation | Pydantic v2 / pydantic-core (Rust) |
| JSON parsing & serialization | pydantic-core (Rust) |
| `/openapi.json`, `/docs`, `/redoc` | Generated at startup, served statically from Rust |
| Endpoint handlers, `Depends` | Python asyncio (sync handlers run in a thread pool) |

Each request crosses into Python **once** through a small PyO3 bridge (tokio task →
asyncio coroutine → oneshot channel back to Rust).

## Highlights

<div class="grid cards" markdown>

- :material-lightning-bolt: **Rust-speed HTTP core**

    HTTP/1.1 & HTTP/2, keep-alive, routing, query parsing and static docs are handled
    natively by tokio, hyper and axum.

- :material-language-python: **Familiar FastAPI API**

    `FastAPI`, `APIRouter`, decorators, `Annotated` parameters, `Query` / `Path` /
    `Body` / `Header`, `Depends`, `Request` and `Response` classes.

- :material-check-decagram: **Pydantic v2 validation**

    Models, constraints, `Body(embed=True)`, multiple body parameters and FastAPI-style
    `422` validation errors.

- :material-swap-horizontal: **WebSockets built in**

    `@app.websocket(path)` with path/query/header parameters, `Depends`, JSON and
    binary frames, powered by axum's WebSocket implementation.

- :material-cog-play: **Multi-worker mode**

    `app.run(..., workers=N)` pre-forks workers that share one listening socket for
    near-linear throughput scaling.

- :material-file-document: **OpenAPI 3.1 + Swagger UI + ReDoc**

    Generated at startup from your routes and Pydantic models, served straight from
    the Rust core.

</div>

## Benchmarks at a glance

Apple M4 Pro, macOS, release build. Aggregate throughput of 4 parallel
`ab -k -n 15000 -c 25` processes (100 concurrent keep-alive connections):

| Server | `GET /ping` |
| --- | --- |
| fastapi-rs — 1 worker | ~40,200 req/s |
| fastapi-rs — 2 workers | ~60,500 req/s |
| fastapi-rs — 4 workers | ~78,300 req/s |
| FastAPI + uvicorn (1 worker) | ~9,200 req/s |

[See the benchmarks page :material-arrow-right:](performance/benchmarks.md){ .md-button }
