# میان‌افزار و چرخهٔ عمر

## میان‌افزار HTTP

میان‌افزار HTTP را با `@app.middleware("http")` ثبت کنید. تابع شما `Request` و یک
قابل‌فراخوانی `call_next` را می‌گیرد و باید یک `Response` برگرداند:

```python
from fastapi_rs import FastAPI, Request

app = FastAPI()

@app.middleware("http")
async def add_timing_header(request: Request, call_next):
    response = await call_next(request)
    response.headers["x-powered-by"] = "fastapi-rs"
    return response
```

- `call_next(request)` میان‌افزار بعدی و در نهایت هندلر مسیر را اجرا می‌کند و `Response`
  هندلر را برمی‌گرداند.
- می‌توانید درخواست را بررسی یا تغییر دهید، با پاسخ خودتان مسیر را کوتاه کنید و پاسخ را
  تغییر دهید (هدرها، وضعیت، کوکی‌ها، بدنه).
- داده‌ها را می‌توان از طریق `request.state` با هندلرها به اشتراک گذاشت.
- فقط میان‌افزار `"http"` پشتیبانی می‌شود؛ نوع‌های دیگر `ValueError` می‌دهند.
- چند میان‌افزار مثل لایه‌ها روی هم قرار می‌گیرند: میان‌افزاری که **آخر** ثبت شده outermost
  است (اولین کسی که درخواست را می‌بیند و آخرین کسی که پاسخ را می‌بیند).

```python
from fastapi_rs import FastAPI, JSONResponse, Request

@app.middleware("http")
async def auth(request: Request, call_next):
    request.state.user = request.headers.get("x-user", "anonymous")
    if request.headers.get("x-block") == "1":
        return JSONResponse({"detail": "Blocked"}, status_code=403)
    return await call_next(request)
```

## چرخهٔ عمر (startup و shutdown)

یک context manager غیرهمگام به `FastAPI(lifespan=...)` بدهید؛ معمولاً با
`contextlib.asynccontextmanager` ساخته می‌شود:

```python
from contextlib import asynccontextmanager
from fastapi_rs import FastAPI

@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.items = {"loaded": True}   # startup
    print("starting up")
    yield
    print("shutting down")               # shutdown

app = FastAPI(lifespan=lifespan)

@app.get("/state")
async def state():
    return {"value": getattr(app.state, "value", None)}
```

- کد قبل از `yield` در زمان راه‌اندازی اجرا می‌شود، پیش از آنکه سرور درخواست‌ها را بپذیرد.
- کد بعد از `yield` در زمان خاموشی اجرا می‌شود، پس از آنکه سرور سرویس‌دهی را متوقف کرد.
- می‌توان وضعیت را روی `app.state` نگه داشت و در هندلرها خواند.
- در حالت چندکارگری، `lifespan` **یک بار برای هر پروسهٔ کارگر** اجرا می‌شود (وضعیت درون
  حافظه بین کارگرها مشترک نیست).

## خاموشی ملایم

- `SIGINT` (Ctrl+C) و `SIGTERM` سرور را به‌صورت ملایم متوقف می‌کنند: سرور پذیرش اتصال‌های
  جدید را متوقف می‌کند، listener را می‌بندد و سپس shutdown مربوط به lifespan را اجرا
  می‌کند.
- `app.stop()` سروری را که در یک thread دیگر اجرا شده متوقف می‌کند.
- با `port=0` یک پورت آزاد انتخاب می‌شود؛ خط راه‌اندازی پورت واقعی را چاپ می‌کند و در حالت
  تک‌کارگری `app.port` تا وقتی سرور در حال اجراست آن را برمی‌گرداند.

```python
import threading

thread = threading.Thread(target=app.run, kwargs={"host": "127.0.0.1", "port": 0})
thread.start()
# ... wait until app.port is set ...
app.stop()
thread.join()
```
