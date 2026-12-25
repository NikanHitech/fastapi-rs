# استریم و SSE

`StreamingResponse` بدنهٔ پاسخ را به‌صورت تدریجی و هم‌زمان با تولید تکه‌ها توسط یک مولد
async (یا sync) ارسال می‌کند. هدرها بلافاصله فرستاده می‌شوند و هر تکه به محض `yield`
شدن به کلاینت می‌رسد؛ بنابراین لازم نیست کل بدنه در حافظه بافر شود.

## StreamingResponse

```python
import asyncio
from fastapi_rs import FastAPI, StreamingResponse

app = FastAPI()

@app.get("/stream")
async def stream():
    async def gen():
        for i in range(5):
            yield f"chunk {i}\n"
            await asyncio.sleep(0.5)

    return StreamingResponse(gen(), media_type="text/plain")
```

```python
StreamingResponse(
    content,              # async iterable or sync iterable of str / bytes
    status_code=200,
    headers=None,
    media_type=None,
)
```

- هر `yield` (یا هر عضو یک iterable معمولی) یک تکهٔ استریم می‌شود. تکه‌ها می‌توانند
  `str` (با کدگذاری UTF-8) یا `bytes` باشند.
- هدر `Content-Length` فرستاده نمی‌شود؛ بدنه در HTTP/1.1 از chunked transfer encoding و
  در HTTP/2 از فریم‌های DATA استفاده می‌کند.
- برگرداندن `StreamingResponse` مثل هر `Response` دیگری `response_model` را دور می‌زند.
- کد وضعیت و هدرها پیش از اولین تکه مشخص می‌شوند. اگر مولد بعد از شروع استریم خطا بدهد،
  اتصال بسته می‌شود و بدنهٔ ناقص پایان می‌یابد.
- اگر کلاینت قطع شود، مولد بسته می‌شود (`aclose`/`close` فراخوانی می‌شود) و تکهٔ جدیدی
  تولید نمی‌شود.
- پاک‌سازی وابستگی‌های `yield`دار **پس از پایان استریم** اجرا می‌شود، نه پیش از ارسال
  بدنه.
- پاسخ‌های استریم با `@app.middleware("http")` کار می‌کنند؛ میان‌افزار می‌تواند وضعیت و
  هدرها را پیش از شروع استریم بررسی یا تغییر دهد.

## Server-Sent Events (SSE)

مقدار `media_type="text/event-stream"` را تنظیم کنید و رویدادهای قالب‌بندی‌شده `yield`
کنید:

```python
import asyncio
import json
from fastapi_rs import FastAPI, StreamingResponse

app = FastAPI()

@app.get("/events")
async def events():
    async def gen():
        for i in range(10):
            payload = json.dumps({"tick": i})
            yield f"data: {payload}\n\n"
            await asyncio.sleep(1)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "cache-control": "no-cache",
            "x-accel-buffering": "no",  # disable buffering in nginx-like proxies
        },
    )
```

برای تست از ترمینال: `curl -N http://127.0.0.1:8000/events`. هر رویداد به محض `yield`
شدن تحویل داده می‌شود.

!!! tip "پروکسی‌های معکوس"

    اگر پشت nginx یا پروکسی دیگری مستقر می‌کنید، بافر پاسخ را غیرفعال کنید (برای nginx
    همان هدر `X-Accel-Buffering: no` در بالا) تا کلاینت‌ها تکه‌ها را بلافاصله دریافت کنند.

## نکات

- سمت پایتون تکه‌ها را در یک کانال Rust می‌ریزد؛ تکه‌ها بدون backpressure بافر می‌شوند،
  بنابراین اگر کلاینت بسیار کندتر از تولیدکننده باشد مراقب حافظه باشید.
- NDJSON، دانلودهای بزرگ و دنبال‌کردن لاگ‌ها هم با همین الگو انجام می‌شوند — فقط
  `media_type` مناسب را بگذارید و تکه‌ها را `yield` کنید.
