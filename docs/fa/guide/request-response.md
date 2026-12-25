# درخواست و پاسخ

## شیء `Request`

پارامتری با نوع `Request` تعریف کنید تا درخواست جاری به‌صورت خودکار به آن تزریق شود:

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

| ویژگی | توضیح |
| --- | --- |
| `request.method` | متد HTTP، مثلاً `"GET"` |
| `request.path` | مسیر درخواست، مثلاً `"/inspect/alice"` |
| `request.headers` | نگاشت هدرها بدون حساسیت به بزرگی و کوچکی حروف: `get`، `in`، `[]`، `items()`، `keys()`، `raw` |
| `request.query_params` | پارامترهای query: `get(key)`، `getlist(key)`، `multi_items()`، `items()`، `in` و پیمایش |
| `request.path_params` | دیکشنری مقادیر خام پارامترهای مسیر |
| `request.cookies` | کوکی‌های تجزیه‌شده به‌صورت `dict[str, str]` |
| `request.client` | شیء `Address` با `.host` و `.port` |
| `request.url` | شیء URL؛ `str(request.url)` آدرس کامل را همراه با query برمی‌گرداند |
| `request.state` | فضای نام مخصوص هر درخواست برای اشتراک داده بین میان‌افزار و هندلرها |
| `await request.body()` | بدنهٔ خام به‌صورت `bytes` |
| `await request.json()` | بدنهٔ JSON تجزیه‌شده (نتیجه کش می‌شود) |

## برگرداندن داده

برگرداندن یک `dict`، `list`، مقدار ساده یا مدل Pydantic یک پاسخ JSON با `status_code`
مسیر (پیش‌فرض `200`) می‌فرستد:

```python
@app.post("/items", status_code=201, response_model=Item)
async def create_item(item: Item):
    return item
```

وقتی `response_model` مشخص باشد، مقدار بازگشتی از طریق آن مدل اعتبارسنجی و سریال می‌شود
(فیلدهایی که در مدل نیستند حذف می‌شوند).

### کلاس‌های پاسخ

برای کنترل کامل، مستقیماً یک شیء پاسخ برگردانید:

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

| کلاس | `media_type` پیش‌فرض |
| --- | --- |
| `Response` | `None` |
| `JSONResponse` | `application/json` |
| `PlainTextResponse` | `text/plain; charset=utf-8` |
| `HTMLResponse` | `text/html; charset=utf-8` |
| `RedirectResponse` | هدر `location` را تنظیم می‌کند؛ کد وضعیت پیش‌فرض `307` |

برگرداندن یک `Response` باعث نادیده گرفته شدن `response_model` می‌شود و بدنه، کد وضعیت و
هدرهای آن بدون تغییر فرستاده می‌شوند.

با `response.set_cookie(...)` کوکی تنظیم کنید:

```python
@app.get("/login")
async def login():
    response = JSONResponse({"ok": True})
    response.set_cookie("session", "abc123", httponly=True, samesite="lax")
    return response
```

`set_cookie` این آرگومان‌ها را می‌پذیرد: `key`، `value`، `max_age`، `expires`، `path`،
`domain`، `secure`، `httponly` و `samesite`.

### کدهای وضعیت

`fastapi_rs.status` ثابت‌های Starlette/FastAPI را بازتاب می‌دهد:

```python
from fastapi_rs import status

@app.post("/items", status_code=status.HTTP_201_CREATED)
async def create_item(item: Item):
    return item
```

همهٔ اعضای استاندارد `http.HTTPStatus` با قالب `HTTP_<CODE>_<NAME>` در دسترس‌اند (مثلاً
`HTTP_200_OK`، `HTTP_404_NOT_FOUND`، `HTTP_422_UNPROCESSABLE_ENTITY`).

## خطاهای HTTP

در هر جای هندلر یا وابستگی می‌توانید برای برگرداندن پاسخ خطا `HTTPException` پرتاب کنید:

```python
from fastapi_rs import HTTPException

@app.get("/items/{item_id}")
async def get_item(item_id: int):
    if item_id not in items:
        raise HTTPException(status_code=404, detail="Item not found")
    return items[item_id]
```

بدنهٔ پاسخ `{"detail": ...}` است؛ `detail` می‌تواند یک رشته یا هر مقدار قابل سریال‌سازی
به JSON باشد. هدرها را می‌توان به‌صورت دیکشنری داد:

```python
raise HTTPException(
    status_code=403,
    detail={"reason": "forbidden", "code": 7},
    headers={"x-error": "1"},
)
```

اگر `detail` حذف شود، عبارت استاندارد HTTP برای آن کد وضعیت استفاده می‌شود. استثناهای
رسیدگی‌نشده در هندلرها پاسخ `500` با `{"detail": "Internal Server Error"}` برمی‌گردانند.
