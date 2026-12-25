# نقشهٔ راه

## ویژگی‌ها (فاز ۱ — MVP)

- [x] `FastAPI`، `APIRouter` (`prefix`، `tags`، `dependencies`)، `include_router`
- [x] `@app.get/post/put/delete/patch/head/options/trace`، `add_api_route`، `api_route`
- [x] پارامترهای مسیر / query / header / body — هم با سبک `Annotated[T, Query(...)]` و هم
      با سبک مقدار پیش‌فرض
- [x] `Form`، `File`، `UploadFile` (تک‌فایل/چندفایل/اختیاری و پارامتر `bytes`) و
      پارامترهای `Cookie`
- [x] مدل‌های Pydantic v2، محدودیت‌ها (`gt`، `min_length`، `pattern`، …)،
      `Body(embed=True)`، چند پارامتر بدنه
- [x] `Depends` (sync، async، مولدهای sync/async با پاک‌سازی، کش در هر درخواست،
      `use_cache=False`)
- [x] خطاهای اعتبارسنجی `422` به سبک FastAPI و `HTTPException`
- [x] `Response`، `JSONResponse`، `PlainTextResponse`، `HTMLResponse`،
      `RedirectResponse`، `StreamingResponse`، `status`
- [x] `Request` با هدرها، پارامترهای query (`getlist`)، کوکی‌ها، client، URL،
      body/json و state
- [x] `StaticFiles` با `app.mount("/static", StaticFiles(...))` و `CORSMiddleware` با
      `app.add_middleware(...)` (رهگیری واقعی preflight پیش از مسیریابی)
- [x] `@app.middleware("http")`
- [x] `@app.exception_handler(...)` سفارشی (کلاس‌های استثنا، `RequestValidationError`،
      کدهای وضعیت HTTP) و `BackgroundTasks`
- [x] `lifespan` برای startup/shutdown
- [x] طرح‌وارهٔ خودکار OpenAPI 3.1 + Swagger UI + ReDoc
- [x] هندلرها/وابستگی‌های sync در thread pool و asyncها روی event loop
- [x] خاموشی ملایم با `SIGINT` / `SIGTERM`، `app.stop()`، پشتیبانی از `port=0`
- [x] حالت چندکارگری: `app.run(..., workers=N)` — سوکت شنود مشترک pre-fork
      (Linux/macOS)
- [x] WebSocketها: `@app.websocket(path)`، `WebSocket` (`accept`، `receive_*`،
      `send_*`، `close`، `iter_*`)، `WebSocketDisconnect`، پارامترهای
      path/query/header + `Depends`

## نقشهٔ راه

- [x] حالت چندکارگری (listener مشترک pre-fork)
- [x] WebSocketها
- [x] پاسخ‌های جریانی (streaming) / SSE
- [x] آپلود فایل (`Form`، `File`)، `UploadFile`
- [x] `exception_handler` سفارشی، `BackgroundTasks`
- [x] فایل‌های استاتیک (`StaticFiles`، `app.mount(...)`) و `CORSMiddleware`
- [ ] TLS (rustls)
- [ ] بهینه‌سازی‌های بیشتر مسیر داغ و مجموعهٔ تست بار کامل (wrk/oha)

## نسخه‌ها

### منتشرنشده

- `StreamingResponse`: پاسخ‌های استریم/چانک‌شده از iterableهای async یا sync، آمادهٔ SSE،
  با لغو مولد هنگام قطع کلاینت و پاک‌سازی وابستگی‌ها پس از پایان استریم
- `Form`، `File`، `UploadFile`، `Cookie`: تجزیهٔ urlencoded و multipart، اعتبارسنجی
  Pydantic برای فیلدهای فرم، آپلود درون‌حافظه‌ای با حالت‌های تک/چند/اختیاری/بایت خام و
  مستندسازی خودکار فرم، multipart و کوکی در OpenAPI
- هندلرهای سفارشی استثنا (`@app.exception_handler` برای کلاس‌های استثنا، کدهای وضعیت
  HTTP و `RequestValidationError`) و `BackgroundTasks` (تسک‌های sync/async بعد از پاسخ
  یا استریم و پیش از پاک‌سازی وابستگی‌ها)
- `StaticFiles` با `app.mount(...)` (حل امن مسیر، نوع MIME، `html=True`) و
  `CORSMiddleware` با `app.add_middleware(...)` همراه با رهگیری واقعی preflight در روتر
  Rust؛ OpenAPI اکنون پارامترهای تعریف‌شده در وابستگی‌ها و همچنین گزینه‌های `responses=`
  و `response_description` را شامل می‌شود

### v0.2.0 — انتشار روی PyPI

- انتشار روی PyPI: `pip install fastapi-rs` با wheelهای آماده برای Linux، macOS و Windows
- پشتیبانی از WebSocket با قاب‌بندی Rust/axum، پارامترها، وابستگی‌ها و اعتبارسنجی
- حالت چندکارگری با listener مشترک pre-fork، ارسال سیگنال‌ها و `port=0`
- بنچمارک‌ها: مقیاس ۱ → ۲ → ۴ کارگر از ~40.2k → ~60.5k → ~78.3k درخواست بر ثانیه
  روی `GET /ping`

### v0.1.0 — اولین انتشار عمومی (فاز ۱ MVP)

- هستهٔ Rust (PyO3 + tokio + hyper + axum) با مسیریابی، پردازش query و خاموشی ملایم
- API پایتونی سازگار با FastAPI، اعتبارسنجی Pydantic v2، `Depends`، `APIRouter`
- OpenAPI 3.1 + Swagger UI + ReDoc با سرو از هستهٔ Rust
- مجموعهٔ تست یکپارچهٔ pytest و CI با GitHub Actions

برای جزئیات بیشتر
[CHANGELOG](https://github.com/NikanHitech/fastapi-rs/blob/main/CHANGELOG.md) کامل را
ببینید.
