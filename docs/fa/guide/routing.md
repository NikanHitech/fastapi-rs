# مسیریابی

## ساخت اپلیکیشن

```python
from fastapi_rs import FastAPI

app = FastAPI(
    title="My API",
    version="1.0.0",
    description="Example service built with fastapi-rs",
)
```

| آرگومان | پیش‌فرض | توضیح |
| --- | --- | --- |
| `title` | `"FastAPI"` | عنوان API که در OpenAPI و صفحات مستندات نمایش داده می‌شود |
| `version` | `"0.1.0"` | نسخهٔ API در OpenAPI |
| `description` | `""` | توضیح API در OpenAPI |
| `docs_url` | `"/docs"` | مسیر Swagger UI (مقدار `None` آن را غیرفعال می‌کند) |
| `redoc_url` | `"/redoc"` | مسیر ReDoc (مقدار `None` آن را غیرفعال می‌کند) |
| `openapi_url` | `"/openapi.json"` | مسیر طرح‌وارهٔ OpenAPI (مقدار `None` هر سه را غیرفعال می‌کند) |
| `lifespan` | `None` | context manager غیرهمگام برای startup/shutdown (به [میان‌افزار و چرخهٔ عمر](middleware-lifespan.md) نگاه کنید) |
| `debug` | `False` | برای سازگاری با FastAPI پذیرفته می‌شود |

## دکوراتورهای مسیر

```python
@app.get("/items")
async def list_items(): ...

@app.post("/items")
async def create_item(): ...

@app.put("/items/{item_id}")
async def replace_item(item_id: int): ...

@app.patch("/items/{item_id}")
async def update_item(item_id: int): ...

@app.delete("/items/{item_id}")
async def delete_item(item_id: int): ...

@app.head("/items")
async def head_items(): ...

@app.options("/items")
async def options_items(): ...

@app.trace("/items")
async def trace_items(): ...
```

برای چند متد HTTP، یا وقتی می‌خواهید تابعی را به‌صورت دستی ثبت کنید، از `api_route` یا
`add_api_route` استفاده کنید:

```python
@app.api_route("/health", methods=["GET", "HEAD"])
async def health():
    return {"status": "ok"}

async def handler():
    return {"ok": True}

app.add_api_route("/manual", handler, methods=["GET"])
```

## گزینه‌های مسیر

همهٔ دکوراتورها همین آرگومان‌های کلیدی را می‌پذیرند:

| گزینه | پیش‌فرض | توضیح |
| --- | --- | --- |
| `status_code` | `200` | کد وضعیت پیش‌فرض پاسخ |
| `response_model` | `None` | مدل Pydantic / نوعی که مقدار بازگشتی با آن سریال و فیلتر می‌شود |
| `tags` | `None` | تگ‌های OpenAPI برای این عملیات |
| `summary` | `None` | خلاصهٔ کوتاه عملیات (پیش‌فرض: نام تابع) |
| `description` | `None` | توضیح عملیات (پیش‌فرض: docstring) |
| `name` | نام تابع | نام عملیات که در `operationId` مربوط به OpenAPI استفاده می‌شود |
| `include_in_schema` | `True` | مقدار `False` مسیر را از OpenAPI پنهان می‌کند |
| `response_description` | `"Successful Response"` | توضیح پاسخ موفق پیش‌فرض در OpenAPI |
| `responses` | `None` | پاسخ‌های مستند اضافه برای هر کد وضعیت (به [OpenAPI](#openapi-و-مستندات-تعاملی) نگاه کنید) |
| `dependencies` | `None` | لیستی از `Depends(...)` که پیش از هندلر اجرا می‌شوند (به [وابستگی‌ها](dependencies.md) نگاه کنید) |

```python
class ItemOut(BaseModel):
    name: str
    price: float

@app.post(
    "/items",
    status_code=201,
    response_model=ItemOut,
    tags=["items"],
    summary="Create an item",
    description="Stores a new item and returns it.",
)
async def create_item(item: Item):
    return item
```

وقتی `response_model` مشخص باشد، مقدار بازگشتی هندلر از طریق آن اعتبارسنجی و سریال
می‌شود. اگر یک نمونهٔ `Response` برگردانید، `response_model` نادیده گرفته می‌شود و پاسخ
همان‌طور که هست فرستاده می‌شود.

## پارامترهای مسیر و مبدل‌ها

پارامترهای مسیر با `{name}` تعریف می‌شوند و نوعشان از type hint هندلر استنتاج می‌شود:

```python
@app.get("/users/{user_id}")
async def get_user(user_id: int):
    return {"user_id": user_id}
```

مبدل‌های نوع به سبک FastAPI در الگوی مسیر پذیرفته می‌شوند:

| الگو | رفتار |
| --- | --- |
| `/items/{item_id}` | با یک بخش از مسیر تطبیق پیدا می‌کند |
| `/items/{item_id:int}` | تطبیق مثل بالا؛ مقدار با type hint `int` اعتبارسنجی می‌شود |
| `/files/{file_path:path}` | با بقیهٔ مسیر، شامل `/`، تطبیق پیدا می‌کند |

اعتبارسنجی همیشه بر اساس type hint (و محدودیت‌های Pydantic) انجام می‌شود؛ بنابراین مقدار
غیرعدد برای پارامتر `int` پاسخ `422` می‌دهد، نه `404`.

مسیرهای ناموجود و متدهای پشتیبانی‌نشده خطاهای JSON تولیدشده توسط روتر Rust را برمی‌گردانند:

```json
{"detail": "Not Found"}
```

```json
{"detail": "Method Not Allowed"}
```

## روترها

از `APIRouter` برای گروه‌بندی مسیرها و به اشتراک گذاشتن prefix، تگ‌ها و وابستگی‌ها
استفاده کنید:

```python
from fastapi_rs import APIRouter, Depends, FastAPI

app = FastAPI()
router = APIRouter(prefix="/api", tags=["api"])

async def pagination(skip: int = 0, limit: int = 10) -> dict[str, int]:
    return {"skip": skip, "limit": limit}

@router.get("/items")
async def list_items(page: dict[str, int] = Depends(pagination)):
    return {"page": page}

@app.include_router(router)
```

افزودن یک prefix دیگر هنگام include کردن روتر، با prefix خود روتر ترکیب می‌شود:

```python
from typing import Annotated
from fastapi_rs import APIRouter, Depends, FastAPI, Header, HTTPException

app = FastAPI()
router = APIRouter(prefix="/api", tags=["api"])

async def verify_token(x_token: Annotated[str, Header()]) -> None:
    if x_token != "secret":
        raise HTTPException(status_code=403, detail="Forbidden")

app.include_router(
    router,
    prefix="/v1",
    tags=["v1"],
    dependencies=[Depends(verify_token)],
)
```

مسیر نهایی برابر است با prefix اپلیکیشن + prefix مربوط به include + prefix روتر + مسیر
مسیر. `tags` به تگ‌های روتر اضافه می‌شوند و `dependencies` برای همهٔ مسیرهای روتر اجرا
می‌شوند. روترها را می‌توان در روترهای دیگر هم include کرد.

## OpenAPI و مستندات تعاملی

`/openapi.json` یک سند OpenAPI 3.1 است که در زمان راه‌اندازی از روی مسیرها، تگ‌ها،
docstringها، پارامترها، بدنه‌های درخواست، `response_model` و طرح‌واره‌های Pydantic تولید
می‌شود. پارامترهای مسیر، پارامترهای query، بدنه‌های درخواست و پاسخ‌های `422` به‌صورت
خودکار مستند می‌شوند.

- `/docs` رابط Swagger UI را نمایش می‌دهد.
- `/redoc` رابط ReDoc را نمایش می‌دهد.
- هر سه اندپوینت یک بار در زمان راه‌اندازی تولید و به‌صورت استاتیک توسط هستهٔ Rust سرو
  می‌شوند.
- با `docs_url=None`، `redoc_url=None` یا `openapi_url=None` می‌توانید آن‌ها را غیرفعال
  کنید. غیرفعال کردن `openapi_url` باعث غیرفعال شدن `/docs` و `/redoc` هم می‌شود.

می‌توانید طرح‌وارهٔ تولیدشده را به‌صورت برنامه‌نویسی با `app.openapi()` ببینید.

### پاسخ‌های اضافه

پاسخ‌های غیرپیش‌فرض را با `responses={...}` مستند کنید. هر مقدار می‌تواند یک شیء پاسخ
خام OpenAPI (با `description`، `content`، …) یا یک مدل/نوع Pydantic از طریق `"model"`
باشد:

```python
class ErrorOut(BaseModel):
    detail: str

@app.get(
    "/items/{item_id}",
    response_model=ItemOut,
    response_description="The requested item",
    responses={
        404: {"model": ErrorOut, "description": "Item not found"},
        403: {"description": "Forbidden"},
    },
)
async def get_item(item_id: int):
    ...
```

پارامترهایی که داخل وابستگی‌های `Depends` تعریف می‌شوند (هدر، کوکی، query، مسیر)
به‌صورت خودکار در عملیات OpenAPI قرار می‌گیرند.
