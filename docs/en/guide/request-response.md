# Request & response

## The `Request` object

Declare a parameter typed as `Request` and it is injected with the current request:

```python
from fastapi_rs import Request

@app.post("/inspect/{name}")
async def inspect(name: str, request: Request, q: str | None = None):
    body = await request.json()
    return {
        "method": request.method,
        "path": request.path,
        "name": name,
        "q": q,
        "q_list": request.query_params.getlist("q"),
        "client_header": request.headers.get("x-client"),
        "cookie": request.cookies.get("session"),
        "body": body,
        "url": str(request.url),
        "client_host": request.client.host,
    }
```

| Attribute | Description |
| --- | --- |
| `request.method` | HTTP method, e.g. `"GET"` |
| `request.path` | Request path, e.g. `"/inspect/alice"` |
| `request.headers` | Case-insensitive header mapping: `get`, `in`, `[]`, `items()`, `keys()`, `raw` |
| `request.query_params` | Query parameters: `get(key)`, `getlist(key)`, `multi_items()`, `items()`, `in`, iteration |
| `request.path_params` | Dict of raw path parameter strings |
| `request.cookies` | Parsed cookies as a `dict[str, str]` |
| `request.client` | `Address` with `.host` and `.port` |
| `request.url` | URL object; `str(request.url)` rebuilds the full URL including the query string |
| `request.state` | Per-request namespace for sharing data between middleware and handlers |
| `await request.body()` | Raw body as `bytes` |
| `await request.json()` | Parsed JSON body (result is cached) |

## Returning data

Returning a `dict`, `list`, scalar or Pydantic model sends a JSON response with the
route's `status_code` (default `200`):

```python
@app.post("/items", status_code=201, response_model=Item)
async def create_item(item: Item):
    return item
```

When `response_model` is set, the return value is validated and serialized through that
model (fields not in the model are filtered out).

### Response classes

For full control, return a response object directly:

```python
from fastapi_rs import (
    FastAPI,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)

app = FastAPI()

@app.get("/json")
async def json_response():
    return JSONResponse({"ok": True}, status_code=202, headers={"x-custom": "yes"})

@app.get("/text")
async def text_response():
    return PlainTextResponse("hello")

@app.get("/html")
async def html_response():
    return HTMLResponse("<h1>Hello</h1>")

@app.get("/bytes")
async def custom_response():
    return Response(
        content=b"raw-bytes",
        status_code=203,
        media_type="application/octet-stream",
        headers={"x-r": "1"},
    )

@app.get("/redirect")
async def redirect():
    return RedirectResponse("/json", status_code=307)
```

| Class | Default `media_type` |
| --- | --- |
| `Response` | `None` |
| `JSONResponse` | `application/json` |
| `PlainTextResponse` | `text/plain; charset=utf-8` |
| `HTMLResponse` | `text/html; charset=utf-8` |
| `RedirectResponse` | sets `location`; default status `307` |

Returning a `Response` bypasses `response_model` and sends its body, status code and
headers as-is.

Set cookies with `response.set_cookie(...)`:

```python
@app.get("/login")
async def login():
    response = JSONResponse({"ok": True})
    response.set_cookie("session", "abc123", httponly=True, samesite="lax")
    return response
```

`set_cookie` accepts `key`, `value`, `max_age`, `expires`, `path`, `domain`, `secure`,
`httponly` and `samesite`.

### Status codes

`fastapi_rs.status` mirrors Starlette/FastAPI constants:

```python
from fastapi_rs import status

@app.post("/items", status_code=status.HTTP_201_CREATED)
async def create_item(item: Item):
    return item
```

All standard `http.HTTPStatus` members are exposed as `HTTP_<CODE>_<NAME>` (for example
`HTTP_200_OK`, `HTTP_404_NOT_FOUND`, `HTTP_422_UNPROCESSABLE_ENTITY`).

## HTTP exceptions

Raise `HTTPException` anywhere in a handler or dependency to return an error response:

```python
from fastapi_rs import HTTPException

@app.get("/items/{item_id}")
async def get_item(item_id: int):
    if item_id not in items:
        raise HTTPException(status_code=404, detail="Item not found")
    return items[item_id]
```

The response body is `{"detail": ...}`; `detail` may be a string or any JSON-serializable
value. `headers` can be provided as a dict:

```python
raise HTTPException(
    status_code=403,
    detail={"reason": "forbidden", "code": 7},
    headers={"x-error": "1"},
)
```

If `detail` is omitted, the standard HTTP phrase for the status code is used. Unhandled
exceptions in handlers return `500` with `{"detail": "Internal Server Error"}`.
