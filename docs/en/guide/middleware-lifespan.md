# Middleware & lifespan

## HTTP middleware

Register HTTP middleware with `@app.middleware("http")`. The function receives the
`Request` and a `call_next` callable, and must return a `Response`:

```python
from fastapi_rs import FastAPI, Request

app = FastAPI()

@app.middleware("http")
async def add_timing_header(request: Request, call_next):
    response = await call_next(request)
    response.headers["x-powered-by"] = "fastapi-rs"
    return response
```

- `call_next(request)` runs the next middleware and finally the route handler, returning
  the handler's `Response`.
- You can inspect or modify the request, short-circuit with your own response, and modify
  the response (headers, status, cookies, body).
- Data can be shared with handlers through `request.state`.
- Only `"http"` middleware is supported; other types raise `ValueError`.
- Multiple middleware compose like layers: the middleware registered **last** is the
  outermost one (it sees the request first and the response last).

```python
from fastapi_rs import FastAPI, JSONResponse, Request

@app.middleware("http")
async def auth(request: Request, call_next):
    request.state.user = request.headers.get("x-user", "anonymous")
    if request.headers.get("x-block") == "1":
        return JSONResponse({"detail": "Blocked"}, status_code=403)
    return await call_next(request)
```

## Lifespan (startup & shutdown)

Pass an async context manager to `FastAPI(lifespan=...)`, typically built with
`contextlib.asynccontextmanager`:

```python
from contextlib import asynccontextmanager
from fastapi_rs import FastAPI

@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.items = {"loaded": True}   # startup
    print("starting up")
    yield
    print("shutting down")               # shutdown

app = FastAPI(lifespan=lifespan)

@app.get("/state")
async def state():
    return {"value": getattr(app.state, "value", None)}
```

- Code before `yield` runs at startup, before the server accepts requests.
- Code after `yield` runs at shutdown, after the server stops serving.
- State can be stored on `app.state` and read from handlers.
- In multi-worker mode, lifespan runs **once per worker process** (in-memory state is not
  shared between workers).

## Graceful shutdown

- `SIGINT` (Ctrl+C) and `SIGTERM` stop the server gracefully: it stops accepting new
  connections, closes the listener, then runs lifespan shutdown.
- `app.stop()` stops a server running in another thread.
- With `port=0` a free port is chosen; the startup line prints the real port, and in
  single-worker mode `app.port` returns it while the server is running.

```python
import threading

thread = threading.Thread(target=app.run, kwargs={"host": "127.0.0.1", "port": 0})
thread.start()
# ... wait until app.port is set ...
app.stop()
thread.join()
```
