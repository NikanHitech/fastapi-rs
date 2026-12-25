# WebSockets

WebSocket support is built into the Rust core using axum's WebSocket implementation over
tokio. Framing, ping/pong and the close handshake are handled in Rust; the Python handler
only deals with messages.

## Echo example

```python
from fastapi_rs import FastAPI, WebSocket, WebSocketDisconnect

app = FastAPI()

@app.websocket("/ws/{room}")
async def ws_endpoint(websocket: WebSocket, room: str, user: str = "guest"):
    await websocket.accept()
    await websocket.send_json({"room": room, "user": user})
    try:
        while True:
            text = await websocket.receive_text()
            await websocket.send_text(f"[{room}] {user}: {text}")
    except WebSocketDisconnect:
        pass
```

- WebSocket endpoints must be `async def` functions; a sync endpoint raises `TypeError`
  at startup.
- Path, query and header parameters, Pydantic validation and `Depends` all work in
  WebSocket handlers and dependencies, just like HTTP routes.

## Connection lifecycle

The handshake is auto-accepted by the Rust core before your handler runs.
`await websocket.accept()` is kept for FastAPI compatibility and is effectively a no-op;
subprotocol negotiation and rejecting a connection before accepting are not implemented
yet.

- If parameter validation fails (including in dependencies), the connection is closed
  with code `1008` ("Validation error").
- An `HTTPException` raised from the handler closes the connection with code `1000`
  and the detail as the close reason.
- Any other unhandled exception is logged and closes the connection with code `1011`.
- `WebSocketDisconnect` is raised by receive methods when the client disconnects; it
  carries `.code` and `.reason`.
- A plain HTTP request to a WebSocket path is rejected (`400`/`426`).

## `WebSocket` object

| Member | Description |
| --- | --- |
| `await accept(subprotocol=None, headers=None)` | Kept for FastAPI compatibility (handshake is already accepted) |
| `await receive()` | Raw message dict: `{"type": "websocket.receive", "text": ..., "bytes": ...}` |
| `await receive_text()` | Receive a text message |
| `await receive_bytes()` | Receive a binary message |
| `await receive_json(mode="text")` | Receive and parse a JSON message (`mode="binary"` for binary frames) |
| `await send_text(data)` | Send a text message |
| `await send_bytes(data)` | Send a binary message |
| `await send_json(data, mode="text")` | Serialize and send JSON (`mode="binary"` sends it as bytes) |
| `await ping(data=None)` | Send a ping frame |
| `await close(code=1000, reason=None)` | Close the connection with a code and reason |
| `iter_text()` / `iter_bytes()` / `iter_json()` | Async iterators until the client disconnects |
| `headers`, `query_params`, `path_params`, `cookies`, `client`, `url`, `method`, `path` | Same request metadata as `Request` |
| `state` | Per-connection namespace |

### Sending and receiving JSON

```python
@app.websocket("/ws/json")
async def ws_json(websocket: WebSocket):
    await websocket.accept()
    async for item in websocket.iter_json():
        await websocket.send_json({"echo": item})
```

### Binary frames

```python
@app.websocket("/ws/bytes")
async def ws_bytes(websocket: WebSocket):
    await websocket.accept()
    while True:
        try:
            data = await websocket.receive_bytes()
        except WebSocketDisconnect:
            break
        await websocket.send_bytes(b"bin:" + data)
```

### Closing with a custom code and reason

```python
@app.websocket("/ws/close")
async def ws_close(websocket: WebSocket):
    await websocket.accept()
    await websocket.send_text("going away")
    await websocket.close(code=4001, reason="bye")
```

## Dependencies and validation

WebSocket handlers can request path/query/header parameters and dependencies; a
dependency can also request the `WebSocket` object itself:

```python
from typing import Annotated
from fastapi_rs import Depends, Header, WebSocket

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
    ...

@app.websocket("/ws/secure")
async def ws_secure(websocket: WebSocket, x_token: Annotated[str, Header()]):
    await websocket.accept()
    await websocket.send_text("ok:" + x_token)
```

Connecting to `/ws/secure` without the `x-token` header closes the connection with code
`1008`.

## Routers

`APIRouter` supports `@router.websocket(path)` and `add_api_websocket_route(...)`. Router
prefixes, `include_router(prefix=...)` and dependencies apply to WebSocket routes as
well:

```python
from fastapi_rs import APIRouter

ws_router = APIRouter(prefix="/wsapi")

@ws_router.websocket("/ping")
async def ws_ping(websocket: WebSocket):
    await websocket.accept()
    await websocket.send_text("pong")

app.include_router(ws_router)
```

WebSockets also work in [multi-worker mode](workers.md).
