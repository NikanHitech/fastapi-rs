# WebSocketها

پشتیبانی از WebSocket در هستهٔ Rust و با پیاده‌سازی WebSocket کتابخانهٔ axum روی tokio
ساخته شده است. قاب‌بندی (framing)، ping/pong و دست‌دادنِ بستن (close handshake) در Rust
انجام می‌شود و هندلر پایتون فقط با پیام‌ها سر و کار دارد.

## مثال echo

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

- اندپوینت‌های WebSocket باید تابع `async def` باشند؛ اندپوینت sync در زمان راه‌اندازی
  `TypeError` می‌دهد.
- پارامترهای مسیر، query و header، اعتبارسنجی Pydantic و `Depends` همگی در هندلرها و
  وابستگی‌های WebSocket مثل مسیرهای HTTP کار می‌کنند.

## چرخهٔ اتصال

دست‌دادن (handshake) پیش از اجرای هندلر شما توسط هستهٔ Rust به‌صورت خودکار پذیرفته
می‌شود. `await websocket.accept()` فقط برای سازگاری با FastAPI نگه داشته شده و عملاً
بی‌اثر است؛ مذاکرهٔ subprotocol و رد کردن اتصال پیش از accept هنوز پیاده‌سازی نشده‌اند.

- اگر اعتبارسنجی پارامترها (از جمله در وابستگی‌ها) شکست بخورد، اتصال با کد `1008`
  ("Validation error") بسته می‌شود.
- پرتاب `HTTPException` از هندلر اتصال را با کد `1000` و جزئیات به‌عنوان دلیل بستن می‌بندد.
- هر استثنای رسیدگی‌نشدهٔ دیگر در لاگ ثبت می‌شود و اتصال را با کد `1011` می‌بندد.
- متدهای دریافت وقتی کلاینت قطع شود `WebSocketDisconnect` پرتاب می‌کنند که `.code` و
  `.reason` دارد.
- درخواست سادهٔ HTTP به مسیر WebSocket رد می‌شود (`400`/`426`).

## شیء `WebSocket`

| عضو | توضیح |
| --- | --- |
| `await accept(subprotocol=None, headers=None)` | برای سازگاری با FastAPI نگه داشته شده (دست‌دادن قبلاً پذیرفته شده است) |
| `await receive()` | دیکشنری پیام خام: `{"type": "websocket.receive", "text": ..., "bytes": ...}` |
| `await receive_text()` | دریافت پیام متنی |
| `await receive_bytes()` | دریافت پیام باینری |
| `await receive_json(mode="text")` | دریافت و تجزیهٔ پیام JSON (برای فریم باینری `mode="binary"`) |
| `await send_text(data)` | ارسال پیام متنی |
| `await send_bytes(data)` | ارسال پیام باینری |
| `await send_json(data, mode="text")` | سریال‌سازی و ارسال JSON (با `mode="binary"` به‌صورت بایت ارسال می‌شود) |
| `await ping(data=None)` | ارسال فریم ping |
| `await close(code=1000, reason=None)` | بستن اتصال با کد و دلیل مشخص |
| `iter_text()` / `iter_bytes()` / `iter_json()` | پیمایشگر async تا زمان قطع کلاینت |
| `headers`، `query_params`، `path_params`، `cookies`، `client`، `url`، `method`، `path` | همان متادیتای درخواست در `Request` |
| `state` | فضای نام مخصوص هر اتصال |

### ارسال و دریافت JSON

```python
@app.websocket("/ws/json")
async def ws_json(websocket: WebSocket):
    await websocket.accept()
    async for item in websocket.iter_json():
        await websocket.send_json({"echo": item})
```

### فریم‌های باینری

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

### بستن با کد و دلیل سفارشی

```python
@app.websocket("/ws/close")
async def ws_close(websocket: WebSocket):
    await websocket.accept()
    await websocket.send_text("going away")
    await websocket.close(code=4001, reason="bye")
```

## وابستگی‌ها و اعتبارسنجی

هندلرهای WebSocket می‌توانند پارامترهای مسیر/query/header و وابستگی‌ها را درخواست کنند؛
یک وابستگی می‌تواند خود شیء `WebSocket` را هم بگیرد:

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

اتصال به `/ws/secure` بدون هدر `x-token` با کد `1008` بسته می‌شود.

## روترها

`APIRouter` از `@router.websocket(path)` و `add_api_websocket_route(...)` پشتیبانی می‌کند.
prefixهای روتر، `include_router(prefix=...)` و وابستگی‌ها برای مسیرهای WebSocket هم اعمال
می‌شوند:

```python
from fastapi_rs import APIRouter

ws_router = APIRouter(prefix="/wsapi")

@ws_router.websocket("/ping")
async def ws_ping(websocket: WebSocket):
    await websocket.accept()
    await websocket.send_text("pong")

app.include_router(ws_router)
```

WebSocketها در [حالت چندکارگری](workers.md) هم کار می‌کنند.
