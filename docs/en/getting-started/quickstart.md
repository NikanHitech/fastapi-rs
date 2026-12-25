# Quick start

## Install

```bash
pip install fastapi-rs
```

## Hello, fastapi-rs

Create `main.py`:

```python
from fastapi_rs import FastAPI

app = FastAPI(title="My API", version="0.1.0")

@app.get("/")
async def root():
    return {"message": "Hello, fastapi-rs!"}

@app.get("/ping")
async def ping():
    return {"message": "pong"}

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8000)
```

Run it:

```bash
python main.py
```

The server starts on `http://127.0.0.1:8000`. Three extra endpoints are generated for you:

| URL | What it is |
| --- | --- |
| `/docs` | Swagger UI |
| `/redoc` | ReDoc |
| `/openapi.json` | OpenAPI 3.1 schema |

## Path and query parameters

```python
from typing import Annotated
from fastapi_rs import FastAPI, Path, Query

app = FastAPI()

@app.get("/items/{item_id}")
async def read_item(
    item_id: Annotated[int, Path(gt=0)],
    q: Annotated[str | None, Query(max_length=50)] = None,
):
    return {"item_id": item_id, "q": q}
```

- `item_id` comes from the path and must be an integer greater than `0`.
- `q` is an optional query parameter.
- Invalid values produce a FastAPI-style `422` validation error.

## Request bodies with Pydantic

```python
from fastapi_rs import BaseModel, FastAPI

app = FastAPI()

class Item(BaseModel):
    name: str
    price: float

@app.post("/items/{item_id}", status_code=201, response_model=Item)
async def create_item(item_id: int, item: Item):
    return item
```

Send JSON to `POST /items/1`:

```bash
curl -X POST http://127.0.0.1:8000/items/1 \
  -H "content-type: application/json" \
  -d '{"name": "book", "price": 9.5}'
```

The body is parsed and validated by Pydantic v2, and the response is serialized by
pydantic-core.

## Sync and async handlers

```python
@app.get("/sync")
def sync_handler():
    # executed in a thread pool, so blocking code won't block the event loop
    return {"ok": True}

@app.get("/async")
async def async_handler():
    # executed on the asyncio event loop
    return {"ok": True}
```

Both styles work, including in dependencies. Async handlers run on the event loop;
plain `def` handlers are offloaded to a thread pool.

## Next steps

- [Routing](../guide/routing.md) — routers, route options and path converters
- [Parameters & validation](../guide/parameters.md) — `Query`, `Path`, `Header`, `Body` and errors
- [Forms, files & cookies](../guide/forms-files.md) — `Form`, `File`, `UploadFile`, `Cookie`
- [Dependencies](../guide/dependencies.md) — `Depends`, caching and generator teardown
- [Streaming & SSE](../guide/streaming.md) — `StreamingResponse` and Server-Sent Events
- [Exceptions & background tasks](../guide/exceptions-background.md) — `exception_handler`, `BackgroundTasks`
- [Static files & CORS](../guide/static-cors.md) — `StaticFiles`, `CORSMiddleware`
- [WebSockets](../guide/websockets.md) — `@app.websocket(path)`
