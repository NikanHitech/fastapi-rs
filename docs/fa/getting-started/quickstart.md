# شروع سریع

## نصب

```bash
pip install fastapi-rs
```

## سلام، fastapi-rs

فایل `main.py` را بسازید:

```python
from fastapi_rs import FastAPI

app = FastAPI(title="My API", version="0.1.0")

@app.get("/")
async def root():
    return {"message": "Hello, fastapi-rs!"}

@app.get("/ping")
async def ping():
    return {"message": "pong"}

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8000)
```

اجرا کنید:

```bash
python main.py
```

سرور روی `http://127.0.0.1:8000` بالا می‌آید. سه اندپوینت اضافه به‌صورت خودکار برای شما
ساخته می‌شود:

| آدرس | چیست |
| --- | --- |
| `/docs` | Swagger UI |
| `/redoc` | ReDoc |
| `/openapi.json` | طرح‌وارهٔ OpenAPI 3.1 |

## پارامترهای مسیر و query

```python
from typing import Annotated
from fastapi_rs import FastAPI, Path, Query

app = FastAPI()

@app.get("/items/{item_id}")
async def read_item(
    item_id: Annotated[int, Path(gt=0)],
    q: Annotated[str | None, Query(max_length=50)] = None,
):
    return {"item_id": item_id, "q": q}
```

- `item_id` از مسیر خوانده می‌شود و باید عدد صحیحی بزرگ‌تر از `0` باشد.
- `q` یک پارامتر اختیاری query است.
- مقدارهای نامعتبر خطای اعتبارسنجی `422` به سبک FastAPI تولید می‌کنند.

## بدنهٔ درخواست با Pydantic

```python
from fastapi_rs import BaseModel, FastAPI

app = FastAPI()

class Item(BaseModel):
    name: str
    price: float

@app.post("/items/{item_id}", status_code=201, response_model=Item)
async def create_item(item_id: int, item: Item):
    return item
```

یک JSON به `POST /items/1` بفرستید:

```bash
curl -X POST http://127.0.0.1:8000/items/1 \
  -H "content-type: application/json" \
  -d '{"name": "book", "price": 9.5}'
```

بدنه توسط Pydantic v2 تجزیه و اعتبارسنجی می‌شود و پاسخ توسط pydantic-core سریال می‌شود.

## هندلرهای sync و async

```python
@app.get("/sync")
def sync_handler():
    # executed in a thread pool, so blocking code won't block the event loop
    return {"ok": True}

@app.get("/async")
async def async_handler():
    # executed on the asyncio event loop
    return {"ok": True}
```

هر دو سبک کار می‌کنند، از جمله در وابستگی‌ها. هندلرهای async روی event loop اجرا می‌شوند
و هندلرهای معمولی `def` به thread pool منتقل می‌شوند.

## گام‌های بعدی

- [مسیریابی](../guide/routing.md) — روترها، گزینه‌های مسیر و مبدل‌های مسیر
- [پارامترها و اعتبارسنجی](../guide/parameters.md) — `Query`، `Path`، `Header`، `Body` و خطاها
- [فرم‌ها، فایل‌ها و کوکی‌ها](../guide/forms-files.md) — `Form`، `File`، `UploadFile`، `Cookie`
- [وابستگی‌ها](../guide/dependencies.md) — `Depends`، کش کردن و پاک‌سازی مولدها
- [استریم و SSE](../guide/streaming.md) — `StreamingResponse` و Server-Sent Events
- [استثناها و تسک‌های پس‌زمینه](../guide/exceptions-background.md) — `exception_handler`، `BackgroundTasks`
- [فایل‌های استاتیک و CORS](../guide/static-cors.md) — `StaticFiles`، `CORSMiddleware`
- [WebSocketها](../guide/websockets.md) — `@app.websocket(path)`
