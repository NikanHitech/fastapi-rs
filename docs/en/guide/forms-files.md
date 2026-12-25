# Forms, files & cookies

`fastapi-rs` supports HTML form submissions, file uploads and cookie parameters with the
same marker style as FastAPI: `Form(...)`, `File(...)`, `UploadFile` and `Cookie(...)`.
Form and multipart bodies are parsed when any `Form`/`File` parameter is declared, and
scalar form fields are validated by Pydantic v2 just like JSON bodies.

## Form fields

```python
from typing import Annotated
from fastapi_rs import FastAPI, Form

app = FastAPI()

@app.post("/login")
async def login(
    username: Annotated[str, Form()],
    password: Annotated[str, Form(min_length=8)],
    remember: bool = Form(False),
):
    return {"username": username, "remember": remember}
```

- Works with both `application/x-www-form-urlencoded` and `multipart/form-data`.
- Types are validated and coerced by Pydantic: `age: int = Form(...)` parses `"30"` to
  `30`, and invalid values produce `422` errors with `loc: ["body", "age"]`.
- `Form(alias="user-name")` changes the field name; defaults make a field optional.
- `list[str]` accepts repeated fields with the same name. Both the `Annotated` style and
  the default-value style are supported.
- Only route handlers can declare `Form`/`File`; mixing JSON body parameters and
  `Form`/`File` on the same endpoint raises `TypeError` at startup.

## File uploads

```python
from fastapi_rs import FastAPI, File, Form, UploadFile

app = FastAPI()

@app.post("/upload")
async def upload(
    file: UploadFile = File(...),
    note: str = Form(""),
):
    content = await file.read()
    return {
        "filename": file.filename,
        "content_type": file.content_type,
        "size": file.size,
        "note": note,
        "text": content.decode(),
    }
```

`UploadFile` exposes:

| Member | Description |
| --- | --- |
| `filename` | Name of the uploaded file |
| `content_type` | Content-Type of the part (for example `text/plain`) |
| `headers` | Per-part headers (`Headers`, case-insensitive `.get`) |
| `size` | Size of the file in bytes |
| `file` | Underlying `io.BytesIO` buffer |
| `await read(size=-1)` | Read bytes from the current position |
| `await write(data)` | Write bytes into the buffer |
| `await seek(offset)` | Move the read/write position |
| `await close()` | Close the buffer (also done automatically after the request) |

### Raw bytes, multiple files and optional files

```python
from typing import Annotated
from fastapi_rs import File, UploadFile

@app.post("/upload-bytes")
async def upload_bytes(data: Annotated[bytes, File()]):
    return {"size": len(data)}

@app.post("/upload-many")
async def upload_many(files: list[UploadFile] = File(...)):
    return {"names": [f.filename for f in files]}

@app.post("/upload-optional")
async def upload_optional(file: UploadFile | None = File(None)):
    return {"filename": file.filename if file else None}
```

- `bytes` (or `list[bytes]`) returns the raw file content instead of an `UploadFile`.
- A missing required field or file produces a `422` error with `loc: ["body", "<name>"]`.
- Files are kept in memory and released after the request finishes (or after a streaming
  response ends). The regular 100 MiB request-body limit applies.

## Cookie parameters

```python
from typing import Annotated
from fastapi_rs import Cookie

@app.get("/cookie")
async def read_cookie(session: Annotated[str | None, Cookie()] = None):
    return {"session": session}
```

- `Cookie(alias="...")` overrides the cookie name; defaults make it optional.
- Missing required cookies produce `422` with `loc: ["cookie", "<name>"]`.
- You can also inspect all cookies with `request.cookies`.

## OpenAPI

`Form` and `File` parameters are documented in the request body as
`application/x-www-form-urlencoded` (forms only) or `multipart/form-data` (when any file
is present), with `format: "binary"` for files and arrays of binary strings for
`list[UploadFile]`. `Cookie` parameters appear with `"in": "cookie"`. They are visible in
`/openapi.json`, `/docs` and `/redoc` automatically.
