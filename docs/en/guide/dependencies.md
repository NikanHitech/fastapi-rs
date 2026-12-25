# Dependencies

Dependencies let you share logic — authentication, database sessions, pagination — between
endpoints. `fastapi-rs` supports `Depends` with sync and async callables, nested
dependencies, per-request caching and generator teardown.

## Basic usage

```python
from typing import Annotated
from fastapi_rs import Depends, FastAPI, Header

app = FastAPI()

async def get_token(x_token: Annotated[str, Header()]) -> str:
    return x_token

async def get_user(token: Annotated[str, Depends(get_token)]) -> dict[str, str]:
    return {"user": "admin", "token": token}

@app.get("/me")
async def me(user: Annotated[dict[str, str], Depends(get_user)]):
    return user
```

The default-marker style works as well:

```python
@app.get("/me")
async def me(user: dict[str, str] = Depends(get_user)):
    return user
```

Dependencies use the same parameter system as endpoints: they can declare query, path,
header and body parameters (or `Request`), and they can depend on other dependencies to
any depth.

## Sync and async dependencies

```python
def sync_dependency() -> str:
    # runs in a thread pool
    return "sync"

async def async_dependency() -> str:
    # runs on the asyncio event loop
    return "async"

@app.get("/mixed")
async def mixed(a: str = Depends(sync_dependency), b: str = Depends(async_dependency)):
    return {"a": a, "b": b}
```

## Caching per request

Within a single request, a dependency is called once and its result is reused for every
parameter (and nested dependency) that asks for it:

```python
counter = {"n": 0}

async def count_dep() -> int:
    counter["n"] += 1
    return counter["n"]

@app.get("/cached")
async def cached(a: int = Depends(count_dep), b: int = Depends(count_dep)):
    # a == b: count_dep ran once for this request
    return {"a": a, "b": b}
```

To get a fresh value every time, disable caching with `use_cache=False`:

```python
@app.get("/uncached")
async def uncached(
    a: int = Depends(count_dep, use_cache=False),
    b: int = Depends(count_dep, use_cache=False),
):
    return {"a": a, "b": b}
```

The cache is per request: the next request calls `count_dep` again.

## Generator dependencies (teardown)

A dependency that `yield`s a value runs its setup before the handler and its teardown
after the response is generated — even when the handler raises `HTTPException`. Both
async generators and plain sync generators are supported:

=== "Async generator"

    ```python
    async def db_session():
        print("open")
        yield "session"
        print("close")

    @app.get("/session")
    async def session_route(s: str = Depends(db_session)):
        return {"session": s}
    ```

=== "Sync generator"

    ```python
    def sync_session():
        print("open")
        yield "sync-session"
        print("close")

    @app.get("/sync-session")
    async def sync_session_route(s: str = Depends(sync_session)):
        return {"session": s}
    ```

For the async example above, the order is `open` → handler → response → `close`.

## Dependencies on routes and routers

To run a dependency for its side effects without injecting its result, pass it in
`dependencies=[...]` on a route decorator, on `APIRouter(...)`, or on
`include_router(...)`:

```python
from typing import Annotated
from fastapi_rs import APIRouter, Depends, FastAPI, Header, HTTPException

app = FastAPI()

async def verify_token(x_token: Annotated[str, Header()]):
    if x_token != "secret":
        raise HTTPException(status_code=403, detail="Forbidden")

@app.get("/protected", dependencies=[Depends(verify_token)])
async def protected():
    return {"ok": True}

router = APIRouter(prefix="/admin", dependencies=[Depends(verify_token)])

@router.get("/stats")
async def stats():
    return {"stats": []}

app.include_router(router)
```

Dependencies attached to an `APIRouter` or passed to `include_router` apply to every
route of that router. If any dependency fails validation, the route handler isn't called
and the `422` response includes the dependency's parameter errors.

## Dependencies in WebSockets

`Depends` also works in WebSocket endpoints; a dependency can read query/path/header
parameters and request the `WebSocket` object itself. See [WebSockets](websockets.md).
