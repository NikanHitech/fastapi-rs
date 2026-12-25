# Exceptions & background tasks

## Custom exception handlers

By default an unhandled `HTTPException` is converted to `{"detail": ...}` and validation
errors become `422` responses. Register your own handlers with
`@app.exception_handler(...)`:

```python
from fastapi_rs import FastAPI, JSONResponse, Request

app = FastAPI()

class PaymentRequired(Exception):
    def __init__(self, plan: str):
        self.plan = plan

@app.exception_handler(PaymentRequired)
async def payment_required_handler(request: Request, exc: PaymentRequired):
    return JSONResponse(
        {"error": "payment_required", "plan": exc.plan, "path": request.path},
        status_code=402,
    )

@app.get("/premium")
async def premium():
    raise PaymentRequired("pro")
```

- Handlers receive the `Request` and the raised exception and must return a `Response`
  (`JSONResponse`, `PlainTextResponse`, `Response`, …). They can be `async def` or plain
  `def` functions.
- Handlers are matched along the exception's class hierarchy (MRO), so a handler for
  `Exception` catches everything without a more specific handler.
- You can also register a handler for an **HTTP status code**; it applies to
  `HTTPException`s with that status code:

```python
@app.exception_handler(404)
async def not_found_handler(request: Request, exc: HTTPException):
    return JSONResponse({"missing": request.path}, status_code=404)
```

- Override `RequestValidationError` to customize `422` responses:

```python
from fastapi_rs import RequestValidationError

@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    return JSONResponse({"errors": exc.errors(), "invalid": True}, status_code=400)
```

- The same handler pipeline is used with or without middleware, and responses returned
  by handlers pass through HTTP middleware.
- If no handler matches, `HTTPException` keeps the default JSON format, validation
  errors return `422`, and unexpected exceptions return `500` with
  `{"detail": "Internal Server Error"}`.
- `add_exception_handler(exc_class, handler)` is the non-decorator form.

## BackgroundTasks

Inject `BackgroundTasks` into a handler (or dependency) and add tasks that should run
after the response is produced:

```python
import asyncio
from fastapi_rs import BackgroundTasks, FastAPI

app = FastAPI()

def write_log(message: str):
    with open("audit.log", "a") as f:
        f.write(message + "\n")

async def send_email(to: str, body: str):
    await asyncio.sleep(0.1)
    print("email sent to", to)

@app.post("/signup")
async def signup(email: str, background_tasks: BackgroundTasks):
    background_tasks.add_task(write_log, f"new signup: {email}")
    background_tasks.add_task(send_email, email, "Welcome!")
    return {"ok": True}
```

- `add_task(func, *args, **kwargs)` accepts sync and async callables. Sync callables run
  in the thread pool (so they don't block the event loop); async ones are awaited.
- Tasks run in the order they were added, after the response is returned (and after the
  stream finishes for `StreamingResponse`).
- Errors in a task are logged and do not prevent later tasks from running.
- Background tasks run **before** `yield` dependency teardown, so they can still use
  resources opened by dependencies.
- Tasks added before an exception is raised are not run when the request results in an
  error response.
- `BackgroundTasks` is not available in WebSocket endpoints (raises `TypeError` at
  startup).
