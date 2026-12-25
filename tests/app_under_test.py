"""Application used by the test-suite (kept at module level so type hints resolve)."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path as FsPath
from typing import Annotated

from fastapi_rs import (
    APIRouter,
    BackgroundTasks,
    BaseModel,
    Body,
    Cookie,
    CORSMiddleware,
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    JSONResponse,
    Path,
    PlainTextResponse,
    Query,
    RedirectResponse,
    Request,
    Response,
    StaticFiles,
    StreamingResponse,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)

lifespan_events: list[str] = []
cleanup_log: list[str] = []
sync_cleanup: list[str] = []
dep_counter = {"n": 0}


@asynccontextmanager
async def lifespan(app: FastAPI):
    lifespan_events.append("startup")
    yield
    lifespan_events.append("shutdown")


app = FastAPI(title="Test App", version="1.2.3", description="fastapi-rs test suite", lifespan=lifespan)


@app.middleware("http")
async def add_middleware_header(request: Request, call_next):
    response = await call_next(request)
    response.headers["x-middleware"] = "on"
    return response


class Item(BaseModel):
    name: str
    price: float


class ItemOut(BaseModel):
    name: str
    price: float


@app.get("/ping")
async def ping():
    return {"message": "pong"}


@app.get("/sync")
def sync_endpoint():
    return {"sync": True}


@app.get("/items/{item_id}")
async def get_item(item_id: int, q: str | None = None):
    return {"item_id": item_id, "q": q}


@app.get("/typed/{item_id:int}")
async def typed_item(
    item_id: Annotated[int, Path(gt=0)],
    q: Annotated[str | None, Query(min_length=2, max_length=5)] = None,
):
    return {"item_id": item_id, "q": q}


@app.post("/items", status_code=201, response_model=ItemOut)
async def create_item(item: Item):
    return item


@app.post("/items-embed")
async def create_embed(item: Annotated[Item, Body(embed=True)]):
    return {"received": item}


@app.post("/multi-body")
async def multi_body(item: Item, extra: str = Body(...)):
    return {"item": item, "extra": extra}


@app.get("/query-list")
async def query_list(tag: Annotated[list[str], Query()] = []):
    return {"tags": tag}


async def get_token(x_token: Annotated[str, Header()]) -> str:
    return x_token


async def get_user(token: str = Depends(get_token)) -> dict[str, str]:
    return {"user": "admin", "token": token}


@app.get("/me")
async def me(user: dict[str, str] = Depends(get_user)):
    return user


async def count_dep() -> int:
    dep_counter["n"] += 1
    return dep_counter["n"]


@app.get("/cached")
async def cached(a: int = Depends(count_dep), b: int = Depends(count_dep)):
    return {"a": a, "b": b}


@app.get("/uncached")
async def uncached(
    a: int = Depends(count_dep, use_cache=False),
    b: int = Depends(count_dep, use_cache=False),
):
    return {"a": a, "b": b}


async def db_session():
    cleanup_log.append("open")
    yield "session"
    cleanup_log.append("close")


@app.get("/session")
async def session_route(s: str = Depends(db_session)):
    cleanup_log.append("handler")
    return {"session": s}


def sync_session():
    sync_cleanup.append("open")
    yield "sync-session"
    sync_cleanup.append("close")


@app.get("/sync-session")
async def sync_session_route(s: str = Depends(sync_session)):
    sync_cleanup.append("handler")
    return {"session": s}


@app.get("/error/{code}")
async def error_route(code: int):
    raise HTTPException(status_code=code, detail="custom detail", headers={"x-error": "1"})


@app.get("/error-dict")
async def error_dict():
    raise HTTPException(status_code=400, detail={"reason": "bad", "code": 7})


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
        "state": getattr(request.state, "custom", None),
    }


@app.get("/json-response")
async def json_response():
    return JSONResponse({"ok": True}, status_code=202, headers={"x-custom": "yes"})


@app.get("/text-response")
async def text_response():
    return PlainTextResponse("hello", status_code=200)


@app.get("/custom-response")
async def custom_response():
    return Response(
        content=b"raw-bytes",
        status_code=203,
        media_type="application/octet-stream",
        headers={"x-r": "1"},
    )


@app.get("/redirect")
async def redirect():
    return RedirectResponse("/ping")


router = APIRouter(prefix="/api", tags=["api"])


@router.get("/hello")
async def api_hello():
    return {"hello": "api"}


@router.get("/items/{item_id}")
async def api_item(item_id: int):
    return {"api_item": item_id}


app.include_router(router)


@app.get("/route-dep", dependencies=[Depends(count_dep)])
async def route_dep():
    return {"ok": True}


@app.get("/state")
async def state_route():
    return {"value": getattr(app.state, "value", None)}


# --- WebSocket routes -------------------------------------------------------


async def ws_user(websocket: WebSocket) -> str:
    return websocket.query_params.get("user", "guest")


@app.websocket("/ws/echo/{client_id}")
async def ws_echo(
    websocket: WebSocket,
    client_id: str,
    token: str | None = None,
    user: str = Depends(ws_user),
):
    await websocket.accept()
    await websocket.send_json({"client_id": client_id, "token": token, "user": user})
    try:
        while True:
            data = await websocket.receive_text()
            await websocket.send_text(f"{client_id}:{data}")
    except WebSocketDisconnect:
        pass


@app.websocket("/ws/json")
async def ws_json(websocket: WebSocket):
    await websocket.accept()
    async for item in websocket.iter_json():
        await websocket.send_json({"echo": item})


@app.websocket("/ws/bytes")
async def ws_bytes(websocket: WebSocket):
    await websocket.accept()
    while True:
        try:
            data = await websocket.receive_bytes()
        except WebSocketDisconnect:
            break
        await websocket.send_bytes(b"bin:" + data)


@app.websocket("/ws/secure")
async def ws_secure(websocket: WebSocket, x_token: Annotated[str, Header()]):
    await websocket.accept()
    await websocket.send_text("ok:" + x_token)


@app.websocket("/ws/typed")
async def ws_typed(websocket: WebSocket, n: int):
    await websocket.accept()
    await websocket.send_text(str(n * 2))


@app.websocket("/ws/close")
async def ws_close(websocket: WebSocket):
    await websocket.accept()
    await websocket.send_text("going away")
    await websocket.close(code=4001, reason="bye")


ws_router = APIRouter(prefix="/wsapi")


@ws_router.websocket("/ping")
async def ws_router_ping(websocket: WebSocket):
    await websocket.accept()
    await websocket.send_text("router-pong")


app.include_router(ws_router)


# --- Streaming routes ----------------------------------------------------

stream_events: list[str] = []


async def stream_dep():
    stream_events.append("open")
    yield "dep"
    stream_events.append("close")


@app.get("/stream")
async def stream_route(s: str = Depends(stream_dep)):
    async def gen():
        for i in range(3):
            stream_events.append(f"chunk-{i}")
            yield f"chunk-{i}\n"
            await asyncio.sleep(0.03)
        stream_events.append("done")

    return StreamingResponse(gen(), media_type="text/plain")


@app.get("/stream-sync")
async def stream_sync():
    return StreamingResponse(iter([b"a", "b", b"c"]), media_type="application/octet-stream")


@app.get("/stream-sse")
async def stream_sse():
    async def gen():
        for i in range(3):
            yield f"data: {i}\n\n"
            await asyncio.sleep(0.01)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"cache-control": "no-cache", "x-accel-buffering": "no"},
    )


# --- Form / File / Cookie routes -----------------------------------------


@app.post("/form")
async def form_route(username: Annotated[str, Form()], age: Annotated[int, Form()] = 0):
    return {"username": username, "age": age}


@app.post("/form-default")
async def form_default(name: str = Form(...), note: str = Form("none")):
    return {"name": name, "note": note}


@app.post("/upload")
async def upload(file: UploadFile = File(...), note: str = Form("")):
    content = await file.read()
    return {
        "filename": file.filename,
        "content_type": file.content_type,
        "size": file.size,
        "note": note,
        "content": content.decode(),
    }


@app.post("/upload-bytes")
async def upload_bytes(data: Annotated[bytes, File()]):
    return {"size": len(data), "data": data.decode()}


@app.post("/upload-many")
async def upload_many(files: list[UploadFile] = File(...)):
    out = []
    for f in files:
        out.append({"filename": f.filename, "content": (await f.read()).decode()})
    return {"files": out}


@app.post("/upload-optional")
async def upload_optional(file: UploadFile | None = File(None)):
    if file is None:
        return {"file": None}
    return {"filename": file.filename, "content": (await file.read()).decode()}


@app.get("/cookie")
async def cookie_route(session: Annotated[str | None, Cookie()] = None):
    return {"session": session}


# --- Background tasks & custom exception handlers ------------------------


bg_events: list[str] = []


def bg_sync(tag: str):
    bg_events.append(f"sync:{tag}")


async def bg_async(tag: str):
    await asyncio.sleep(0.01)
    bg_events.append(f"async:{tag}")


@app.get("/background")
async def background_route(background_tasks: BackgroundTasks):
    background_tasks.add_task(bg_sync, "a")
    background_tasks.add_task(bg_async, "b")
    return {"ok": True}


@app.get("/background-stream")
async def background_stream(background_tasks: BackgroundTasks):
    background_tasks.add_task(bg_async, "stream")

    async def gen():
        bg_events.append("stream-start")
        yield "one"
        await asyncio.sleep(0.01)
        yield "two"

    return StreamingResponse(gen(), media_type="text/plain")


class CustomError(Exception):
    def __init__(self, code: str, message: str = "boom"):
        self.code = code
        super().__init__(message)


@app.get("/custom-error")
async def custom_error_route():
    raise CustomError("E42")


@app.exception_handler(CustomError)
async def custom_error_handler(request: Request, exc: CustomError):
    return JSONResponse(
        {"error": exc.code, "message": str(exc), "path": request.path},
        status_code=418,
    )


@app.exception_handler(418)
def teapot_handler(request: Request, exc: HTTPException):
    return JSONResponse(
        {"teapot": exc.detail, "custom": True},
        status_code=418,
        headers={"x-custom-handler": "yes"},
    )


@app.get("/teapot")
async def teapot_route():
    raise HTTPException(status_code=418, detail="short and stout")


# --- Static files, CORS & OpenAPI extras ---------------------------------


class ErrorOut(BaseModel):
    detail: str


@app.get(
    "/responses",
    response_model=ItemOut,
    response_description="The item",
    responses={
        404: {"model": ErrorOut, "description": "Not found"},
        403: {"description": "Forbidden"},
    },
)
async def responses_route():
    return {"name": "x", "price": 1.5}


STATIC_DIR = FsPath(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR, html=True))

app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://example.com"],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["x-token", "content-type"],
    allow_credentials=True,
    expose_headers=["x-total"],
    max_age=123,
)
