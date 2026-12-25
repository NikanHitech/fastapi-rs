---
hide:
  - navigation
  - toc
---

# fastapi-rs

**با سبک FastAPI در پایتون بنویسید؛ روی هستهٔ Rust اجرا کنید.**

`fastapi-rs` تجربهٔ توسعه‌دهندهٔ FastAPI را حفظ می‌کند — دکوراتورها، type hintها، مدل‌های
Pydantic v2، `Depends`، `APIRouter` و OpenAPI/Swagger — در حالی که لایهٔ HTTP، مسیریابی،
استخراج پارامترها، پردازش query و سرو استاتیک مستندات را به یک موتور بومی Rust منتقل
می‌کند که بر پایهٔ **PyO3 + tokio + hyper + axum** ساخته شده است.

[شروع سریع](getting-started/quickstart.md){ .md-button .md-button--primary }
[نصب](getting-started/installation.md){ .md-button }
[گیت‌هاب](https://github.com/NikanHitech/fastapi-rs){ .md-button }

## یک نمونه از fastapi-rs

```python
from fastapi_rs import FastAPI, BaseModel

app = FastAPI()

class Item(BaseModel):
    name: str
    price: float

@app.get("/ping")
async def ping():
    return {"message": "pong"}

@app.post("/items/{item_id}")
async def create_item(item_id: int, item: Item, q: str | None = None):
    return {"item_id": item_id, "item": item, "q": q}

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8000)
```

## چرا fastapi-rs؟

نوشتن با FastAPI لذت‌بخش است، اما در مسیرهای پرترافیک بخش زیادی از کارهای هر درخواست در
پایتون انجام می‌شود. `fastapi-rs` هر چیزی را که به runtime پایتون نیاز ندارد به Rust
منتقل می‌کند و فقط اجرای هندلرها (و تزریق وابستگی) را روی event loop پایتون نگه می‌دارد:

| لایه | محل اجرا |
| --- | --- |
| پذیرش TCP، HTTP/1.1 و HTTP/2، keep-alive | Rust (tokio + hyper + axum) |
| مسیریابی، پارامترهای مسیر، پاسخ‌های 404 / 405 | Rust |
| پردازش query / form و percent-decoding | Rust |
| اعتبارسنجی درخواست | Pydantic v2 / pydantic-core (Rust) |
| تجزیه و سریال‌سازی JSON | pydantic-core (Rust) |
| `/openapi.json`، `/docs`، `/redoc` | تولید در زمان راه‌اندازی، سرو استاتیک از Rust |
| هندلرهای اندپوینت، `Depends` | asyncio پایتون (هندلرهای sync در thread pool اجرا می‌شوند) |

هر درخواست **یک بار** از طریق یک پل کوچک PyO3 وارد پایتون می‌شود (تسک tokio → کوروتین
asyncio → oneshot channel و بازگشت به Rust).

## ویژگی‌های برجسته

<div class="grid cards" markdown>

- :material-lightning-bolt: **هستهٔ HTTP با سرعت Rust**

    HTTP/1.1 و HTTP/2، keep-alive، مسیریابی، پردازش query و مستندات استاتیک به‌صورت بومی
    توسط tokio، hyper و axum مدیریت می‌شوند.

- :material-language-python: **API آشنا برای کاربران FastAPI**

    `FastAPI`، `APIRouter`، دکوراتورها، پارامترهای `Annotated`، `Query` / `Path` /
    `Body` / `Header`، `Depends`، و کلاس‌های `Request` و `Response`.

- :material-check-decagram: **اعتبارسنجی با Pydantic v2**

    مدل‌ها، محدودیت‌ها، `Body(embed=True)`، چند پارامتر بدنه و خطاهای اعتبارسنجی `422` به
    سبک FastAPI.

- :material-swap-horizontal: **پشتیبانی داخلی از WebSocket**

    `@app.websocket(path)` با پارامترهای مسیر/query/header، `Depends`، فریم‌های JSON و
    باینری، مبتنی بر پیاده‌سازی WebSocket در axum.

- :material-cog-play: **حالت چندکارگری**

    `app.run(..., workers=N)` کارگرها را از پیش fork می‌کند تا یک سوکت شنود را به اشتراک
    بگذارند و توان عبوری تقریباً خطی مقیاس بگیرد.

- :material-file-document: **OpenAPI 3.1 + Swagger UI + ReDoc**

    در زمان راه‌اندازی از روی مسیرها و مدل‌های Pydantic تولید و مستقیماً از هستهٔ Rust
    سرو می‌شوند.

</div>

## بنچمارک‌ها در یک نگاه

Apple M4 Pro، macOS، بیلد release. توان عبوری تجمعی ۴ پروسهٔ موازی
`ab -k -n 15000 -c 25` (۱۰۰ اتصال keep-alive هم‌زمان):

| سرور | `GET /ping` |
| --- | --- |
| fastapi-rs — ۱ کارگر | ~40,200 درخواست بر ثانیه |
| fastapi-rs — ۲ کارگر | ~60,500 درخواست بر ثانیه |
| fastapi-rs — ۴ کارگر | ~78,300 درخواست بر ثانیه |
| FastAPI + uvicorn (۱ کارگر) | ~9,200 درخواست بر ثانیه |

[مشاهدهٔ صفحهٔ بنچمارک‌ها :material-arrow-right:](performance/benchmarks.md){ .md-button }
