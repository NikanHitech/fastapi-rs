# فایل‌های استاتیک و CORS

## سرو فایل‌های استاتیک

یک پوشه را با `StaticFiles` روی اپلیکیشن mount کنید:

```python
from fastapi_rs import FastAPI, StaticFiles

app = FastAPI()

app.mount("/static", StaticFiles(directory="static"), name="static")

# Serve `index.html` for directories:
app.mount("/site", StaticFiles(directory="site", html=True))
```

- `directory` می‌تواند رشته یا `pathlib.Path` باشد؛ با `check_dir=True` (پیش‌فرض)، نبودن
  پوشه در زمان راه‌اندازی `RuntimeError` می‌دهد.
- mount مسیرهای `GET` را برای `/static` (ریشهٔ پوشه) و `/static/{path:path}` ثبت می‌کند.
  مسیرهای mountشده در OpenAPI نمایش داده نمی‌شوند (`include_in_schema=False`).
- فایل‌ها در یک thread کارگر خوانده می‌شوند (`asyncio.to_thread`) تا فایل‌های بزرگ event loop
  را بلاک نکنند.
- `Content-Type` از پسوند فایل با `mimetypes` حدس زده می‌شود؛ متن، JSON، جاوااسکریپت و SVG
  پسوند `; charset=utf-8` می‌گیرند. با `html=True` پوشه‌ها به `index.html` خود نگاشت
  می‌شوند و فایل‌های `.html` با `text/html` سرو می‌شوند.
- درخواست‌هایی که از پوشه خارج می‌شوند (مثلاً `/static/..%2fsecret`) و فایل‌های ناموجود
  پاسخ `404` می‌گیرند (`PlainTextResponse("Not Found")`).
- `app.mount(...)` فعلاً از نمونه‌های `StaticFiles` پشتیبانی می‌کند.

## CORS

`CORSMiddleware` را با `app.add_middleware(...)` اضافه کنید:

```python
from fastapi_rs import CORSMiddleware, FastAPI

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://app.example.com"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["authorization", "content-type"],
    expose_headers=["x-total-count"],
    max_age=600,
)
```

| گزینه | پیش‌فرض | توضیح |
| --- | --- | --- |
| `allow_origins` | `()` | مبدأهای مجاز؛ `["*"]` هر مبدأیی را مجاز می‌کند |
| `allow_origin_regex` | `None` | الگوی regex برای تطبیق با کل هدر `Origin` |
| `allow_methods` | `("GET",)` | متدهای مجاز در پاسخ preflight (`["*"]` برای همه) |
| `allow_headers` | `()` | هدرهای درخواست مجاز؛ `["*"]` هدرهای درخواستی را بازمی‌تاباند |
| `allow_credentials` | `False` | افزودن `Access-Control-Allow-Credentials: true` |
| `expose_headers` | `()` | مقدار `Access-Control-Expose-Headers` در پاسخ‌های ساده |
| `max_age` | `600` | مقدار `Access-Control-Max-Age` در پاسخ‌های preflight |

- **درخواست‌های ساده**: پاسخ به مبدأهای مجاز `Access-Control-Allow-Origin`، هدرهای
  credentials/expose و `Vary: Origin` می‌گیرد. مبدأهای غیرمجاز هدر CORS نمی‌گیرند.
- **درخواست‌های preflight** (`OPTIONS` + `Origin` + `Access-Control-Request-Method`) پیش از
  مسیریابی رهگیری می‌شوند، حتی روی مسیرهایی که فقط `GET`/`POST` دارند؛ preflight مجاز
  پاسخ `200` با `Access-Control-Allow-Methods`، `Access-Control-Allow-Headers` و
  `Access-Control-Max-Age` می‌گیرد.
- مبدأ، متد یا هدر غیرمجاز در preflight پاسخ `400` با توضیح متنی ساده می‌دهد. درخواست
  `OPTIONS` بدون هدرهای preflight رهگیری نمی‌شود و پاسخ معمول `405` JSON را می‌گیرد.
- با `allow_origins=["*"]` و `allow_credentials=True`، مبدأ درخواست به‌جای `*` بازتاب داده
  می‌شود (همان‌طور که مرورگرها نیاز دارند). بدون credentials مقدار `*` برگردانده می‌شود.
- CORS در پشتهٔ میان‌افزار قرار دارد: درخواست پیش از سایر میان‌افزارها و هندلرها از آن
  عبور می‌کند و پاسخ‌های هندلرهای استثنا هم هدرهای CORS می‌گیرند. ترتیب ثبت میان‌افزارها
  مهم است — آخرین میان‌افزار ثبت‌شده بیرونی‌ترین است.
