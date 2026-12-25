# Static files & CORS

## Serving static files

Mount a directory on the application with `StaticFiles`:

```python
from fastapi_rs import FastAPI, StaticFiles

app = FastAPI()

app.mount("/static", StaticFiles(directory="static"), name="static")

# Serve `index.html` for directories:
app.mount("/site", StaticFiles(directory="site", html=True))
```

- `directory` can be a string or a `pathlib.Path`; when `check_dir=True` (default) a
  missing directory raises `RuntimeError` at startup.
- The mount registers `GET` routes for `/static` (the directory root) and
  `/static/{path:path}`. Mounted routes are hidden from OpenAPI (`include_in_schema=False`).
- Files are read in a worker thread (`asyncio.to_thread`) so large files don't block the
  event loop.
- `Content-Type` is guessed from the file extension with `mimetypes`; text, JSON,
  JavaScript and SVG get `; charset=utf-8`. With `html=True`, directories resolve to
  their `index.html` and `.html` files use `text/html`.
- Requests that would escape the directory (for example `/static/..%2fsecret`) and
  missing files return `404` (`PlainTextResponse("Not Found")`).
- `app.mount(...)` currently supports `StaticFiles` instances.

## CORS

Add `CORSMiddleware` with `app.add_middleware(...)`:

```python
from fastapi_rs import CORSMiddleware, FastAPI

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://app.example.com"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["authorization", "content-type"],
    expose_headers=["x-total-count"],
    max_age=600,
)
```

| Option | Default | Description |
| --- | --- | --- |
| `allow_origins` | `()` | Allowed origins; `["*"]` allows any origin |
| `allow_origin_regex` | `None` | Regex matched against the full `Origin` header |
| `allow_methods` | `("GET",)` | Methods allowed in preflight responses (`["*"]` for any) |
| `allow_headers` | `()` | Allowed request headers; `["*"]` echoes the requested headers |
| `allow_credentials` | `False` | Adds `Access-Control-Allow-Credentials: true` |
| `expose_headers` | `()` | Value of `Access-Control-Expose-Headers` on simple responses |
| `max_age` | `600` | `Access-Control-Max-Age` for preflight responses |

- **Simple requests**: responses to allowed origins get `Access-Control-Allow-Origin`,
  credentials/expose headers and `Vary: Origin`. Disallowed origins get no CORS headers.
- **Preflight requests** (`OPTIONS` + `Origin` + `Access-Control-Request-Method`) are
  intercepted before routing, even on paths that only define `GET`/`POST`; allowed
  preflights return `200` with `Access-Control-Allow-Methods`,
  `Access-Control-Allow-Headers` and `Access-Control-Max-Age`.
- A disallowed origin, method or header in a preflight returns `400` with a plain-text
  explanation. An `OPTIONS` request without preflight headers is not intercepted and
  returns the normal `405` JSON response.
- With `allow_origins=["*"]` and `allow_credentials=True`, the request's origin is echoed
  instead of `*` (as required by browsers). Without credentials, `*` is returned.
- CORS sits in the middleware stack: the request passes through it before other
  middleware and handlers, and responses from exception handlers get CORS headers too.
  Middleware registration order matters — the last registered middleware is outermost.
