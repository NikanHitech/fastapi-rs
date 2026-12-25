# وابستگی‌ها

وابستگی‌ها به شما اجازه می‌دهند منطق مشترک — احراز هویت، نشست‌های پایگاه داده، صفحه‌بندی
— را بین اندپوینت‌ها به اشتراک بگذارید. `fastapi-rs` از `Depends` با توابع sync و async،
وابستگی‌های تودرتو، کش شدن در هر درخواست و پاک‌سازی (teardown) مولدها پشتیبانی می‌کند.

## استفادهٔ پایه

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

سبک مقدار پیش‌فرض هم کار می‌کند:

```python
@app.get("/me")
async def me(user: dict[str, str] = Depends(get_user)):
    return user
```

وابستگی‌ها از همان سیستم پارامترها استفاده می‌کنند: می‌توانند پارامترهای query، path،
header و body (یا `Request`) تعریف کنند و تا هر عمقی به وابستگی‌های دیگر وابسته باشند.

## وابستگی‌های sync و async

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

## کش کردن در هر درخواست

در یک درخواست، هر وابستگی یک بار فراخوانی می‌شود و نتیجهٔ آن برای همهٔ پارامترها (و
وابستگی‌های تودرتوی) درخواست‌کننده دوباره استفاده می‌شود:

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

برای دریافت مقدار تازه در هر بار، کش را با `use_cache=False` غیرفعال کنید:

```python
@app.get("/uncached")
async def uncached(
    a: int = Depends(count_dep, use_cache=False),
    b: int = Depends(count_dep, use_cache=False),
):
    return {"a": a, "b": b}
```

کش مخصوص هر درخواست است: درخواست بعدی دوباره `count_dep` را صدا می‌زند.

## وابستگی‌های مولد (پاک‌سازی)

وابستگی‌ای که مقدار `yield` می‌کند، بخش راه‌اندازی‌اش پیش از هندلر و بخش پاک‌سازی‌اش بعد
از تولید پاسخ اجرا می‌شود — حتی وقتی هندلر `HTTPException` پرتاب کند. هم مولدهای async و
هم مولدهای sync پشتیبانی می‌شوند:

=== "مولد async"

    ```python
    async def db_session():
        print("open")
        yield "session"
        print("close")

    @app.get("/session")
    async def session_route(s: str = Depends(db_session)):
        return {"session": s}
    ```

=== "مولد sync"

    ```python
    def sync_session():
        print("open")
        yield "sync-session"
        print("close")

    @app.get("/sync-session")
    async def sync_session_route(s: str = Depends(sync_session)):
        return {"session": s}
    ```

در مثال async بالا، ترتیب اجرا `open` → هندلر → پاسخ → `close` است.

## وابستگی روی مسیرها و روترها

برای اجرای یک وابستگی به‌خاطر عوارض جانبی‌اش، بدون تزریق نتیجهٔ آن، آن را در
`dependencies=[...]` روی دکوراتور مسیر، روی `APIRouter(...)` یا روی
`include_router(...)` قرار دهید:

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

وابستگی‌هایی که روی `APIRouter` تعریف می‌شوند یا به `include_router` داده می‌شوند برای
همهٔ مسیرهای آن روتر اجرا می‌شوند. اگر هر وابستگی در اعتبارسنجی شکست بخورد، هندلر مسیر
فراخوانی نمی‌شود و پاسخ `422` خطاهای پارامترهای وابستگی را هم شامل می‌شود.

## وابستگی‌ها در WebSocketها

`Depends` در اندپوینت‌های WebSocket هم کار می‌کند؛ یک وابستگی می‌تواند پارامترهای
query/path/header را بخواند و شیء `WebSocket` را هم درخواست کند. به بخش
[WebSocketها](websockets.md) نگاه کنید.
