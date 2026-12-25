# Parameters & validation

`fastapi-rs` extracts and validates parameters from the request using the same
conventions as FastAPI: type hints plus Pydantic v2. Validation errors are returned as
FastAPI-style `422` responses with `loc`, `msg` and `type` for every invalid field.

## How parameters are detected

Without an explicit marker, each handler parameter is classified like this:

| Declaration | Source |
| --- | --- |
| Name appears in the path template (`/items/{item_id}`) | Path parameter |
| Pydantic `BaseModel`, dataclass, `TypedDict`, `dict`, or a non-scalar collection | Request body |
| Anything else (`int`, `str`, `float`, `bool`, `str \| None`, `Literal[...]`, …) | Query parameter |
| Default is `Query(...)`, `Path(...)`, `Header(...)`, `Body(...)` or `Depends(...)` | Explicit source |

You can always override the inferred source with a marker. Both the `Annotated` style and
the default-value style are supported:

=== "Annotated"

    ```python
    from typing import Annotated
    from fastapi_rs import FastAPI, Query

    app = FastAPI()

    @app.get("/items")
    async def items(q: Annotated[str | None, Query(max_length=50)] = None):
        return {"q": q}
    ```

=== "Default value"

    ```python
    from fastapi_rs import FastAPI, Query

    app = FastAPI()

    @app.get("/items")
    async def items(q: str | None = Query(default=None, max_length=50)):
        return {"q": q}
    ```

## Query parameters

```python
from typing import Annotated
from fastapi_rs import Query

@app.get("/search")
async def search(
    q: Annotated[str, Query(min_length=2, max_length=50, pattern=r"^[a-z0-9 ]+$")],
    page: int = 1,
    tags: Annotated[list[str], Query()] = [],
):
    return {"q": q, "page": page, "tags": tags}
```

- A parameter without a default is required; a default makes it optional.
- `alias="..."` changes the query key, e.g. `Query(alias="item-query")`.
- Pydantic field constraints (`min_length`, `max_length`, `pattern`, `gt`, `ge`, `lt`,
  `le`, `multiple_of`, …) are passed through to the parameter's schema.
- `list[str]` parameters read repeated keys: `?tags=a&tags=b` → `["a", "b"]`. When the
  key is absent, the default (`[]` above) is used.

## Path parameters

```python
from typing import Annotated
from fastapi_rs import Path

@app.get("/items/{item_id}")
async def get_item(item_id: Annotated[int, Path(gt=0)]):
    return {"item_id": item_id}
```

- Path parameters are always required.
- Constraints and aliases work the same way as for query parameters.
- Path templates support FastAPI converters such as `{item_id:int}` and
  `{file_path:path}` — see [Routing](routing.md#path-parameters-and-converters).

## Header parameters

```python
from typing import Annotated
from fastapi_rs import Header

@app.get("/me")
async def me(
    x_token: Annotated[str, Header()],
    user_agent: Annotated[str | None, Header()] = None,
):
    return {"token": x_token, "user_agent": user_agent}
```

- Header names are case-insensitive and underscores are converted to hyphens by default
  (`x_token` reads the `x-token` header). Use `Header(convert_underscores=False)` to read
  an underscore header, or `Header(alias="x-custom")` for an explicit name.
- Required headers that are missing produce a `422` error with `loc: ["header", ...]`.

## Request bodies

### A single Pydantic model

```python
from fastapi_rs import BaseModel

class Item(BaseModel):
    name: str
    price: float

@app.post("/items")
async def create_item(item: Item):
    return item
```

The request body is parsed as JSON and validated against `Item`. Invalid JSON produces
`loc: ["body"]` with `type: "json_invalid"`; invalid or missing fields point to the exact
field, e.g. `loc: ["body", "price"]`.

### Embedding the body

By default the model fields are at the top level of the JSON body. Use `Body(embed=True)`
to nest the model under the parameter name:

```python
from typing import Annotated
from fastapi_rs import Body

@app.post("/items-embed")
async def create_embed(item: Annotated[Item, Body(embed=True)]):
    return {"received": item}
```

Request body: `{"item": {"name": "x", "price": 1}}`.

### Multiple body parameters

When a handler declares more than one body parameter, each one is nested under its own
name automatically:

```python
from fastapi_rs import Body

@app.post("/multi-body")
async def multi_body(item: Item, extra: str = Body(...)):
    return {"item": item, "extra": extra}
```

Request body: `{"item": {"name": "a", "price": 2}, "extra": "yes"}`.

### Scalar bodies

A non-model body parameter can be marked explicitly, e.g. `payload: dict = Body(...)` or
`extra: str = Body(...)`.

!!! note "Body size limit"

    Request bodies are limited to 100 MiB by the Rust core. Larger requests receive
    `413` with `{"detail": "Request Entity Too Large"}`.

## Validation errors

When any parameter fails validation, the handler is not called and the server responds
with status `422`:

```json
{
  "detail": [
    {
      "type": "greater_than",
      "loc": ["path", "item_id"],
      "msg": "Input should be greater than 0",
      "input": "0"
    }
  ]
}
```

Returning custom errors with `HTTPException` is covered in
[Request & response](request-response.md#http-exceptions).
