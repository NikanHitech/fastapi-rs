# استثناها و تسک‌های پس‌زمینه

## هندلرهای سفارشی استثنا

به‌صورت پیش‌فرض هر `HTTPException` رسیدگی‌نشده به `{"detail": ...}` تبدیل می‌شود و خطاهای
اعتبارسنجی پاسخ `422` می‌دهند. هندلرهای خود را با `@app.exception_handler(...)` ثبت کنید:

```python
from fastapi_rs import FastAPI, JSONResponse, Request

app = FastAPI()

class PaymentRequired(Exception):
    def __init__(self, plan: str):
        self.plan = plan

@app.exception_handler(PaymentRequired)
async def payment_required_handler(request: Request, exc: PaymentRequired):
    return JSONResponse(
        {"error": "payment_required", "plan": exc.plan, "path": request.path},
        status_code=402,
    )

@app.get("/premium")
async def premium():
    raise PaymentRequired("pro")
```

- هندلرها `Request` و استثنای پرتاب‌شده را می‌گیرند و باید یک `Response` برگردانند
  (`JSONResponse`، `PlainTextResponse`، `Response`، …). می‌توانند `async def` یا تابع
  معمولی `def` باشند.
- تطبیق هندلرها بر اساس سلسله‌مراتب کلاس استثنا (MRO) انجام می‌شود؛ پس هندلر `Exception`
  همه‌چیز را می‌گیرد مگر هندلر خاص‌تری وجود داشته باشد.
- می‌توانید هندلر را برای یک **کد وضعیت HTTP** هم ثبت کنید؛ برای `HTTPException`هایی با
  همان کد وضعیت اعمال می‌شود:

```python
@app.exception_handler(404)
async def not_found_handler(request: Request, exc: HTTPException):
    return JSONResponse({"missing": request.path}, status_code=404)
```

- برای شخصی‌سازی پاسخ‌های `422`، `RequestValidationError` را override کنید:

```python
from fastapi_rs import RequestValidationError

@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    return JSONResponse({"errors": exc.errors(), "invalid": True}, status_code=400)
```

- همین خط لولهٔ هندلرها، با یا بدون میان‌افزار، استفاده می‌شود و پاسخ‌های برگشتی از
  هندلرها از میان‌افزار HTTP عبور می‌کنند.
- اگر هندلری پیدا نشود، `HTTPException` قالب پیش‌فرض JSON را نگه می‌دارد، خطاهای
  اعتبارسنجی `422` برمی‌گردانند و استثناهای غیرمنتظره پاسخ `500` با
  `{"detail": "Internal Server Error"}` می‌دهند.
- `add_exception_handler(exc_class, handler)` شکل غیردکوراتوری همین کار است.

## BackgroundTasks

`BackgroundTasks` را در هندلر (یا وابستگی) تزریق کنید و تسک‌هایی اضافه کنید که بعد از
تولید پاسخ اجرا شوند:

```python
import asyncio
from fastapi_rs import BackgroundTasks, FastAPI

app = FastAPI()

def write_log(message: str):
    with open("audit.log", "a") as f:
        f.write(message + "\n")

async def send_email(to: str, body: str):
    await asyncio.sleep(0.1)
    print("email sent to", to)

@app.post("/signup")
async def signup(email: str, background_tasks: BackgroundTasks):
    background_tasks.add_task(write_log, f"new signup: {email}")
    background_tasks.add_task(send_email, email, "Welcome!")
    return {"ok": True}
```

- `add_task(func, *args, **kwargs)` هم توابع sync و هم async را می‌پذیرد. توابع sync در
  thread pool اجرا می‌شوند (تا event loop را بلاک نکنند) و asyncها await می‌شوند.
- تسک‌ها به ترتیب اضافه‌شدن و پس از برگشت پاسخ اجرا می‌شوند (برای `StreamingResponse`
  بعد از پایان استریم).
- خطای یک تسک در لاگ ثبت می‌شود و مانع اجرای تسک‌های بعدی نمی‌شود.
- تسک‌های پس‌زمینه **قبل از** پاک‌سازی وابستگی‌های `yield`دار اجرا می‌شوند؛ پس می‌توانند
  از منابع بازشده در وابستگی‌ها استفاده کنند.
- تسک‌هایی که قبل از پرتاب استثنا اضافه شده‌اند، وقتی درخواست به پاسخ خطا ختم شود اجرا
  نمی‌شوند.
- `BackgroundTasks` در اندپوینت‌های WebSocket در دسترس نیست (در زمان راه‌اندازی
  `TypeError` می‌دهد).
