# پارامترها و اعتبارسنجی

`fastapi-rs` پارامترها را با همان قراردادهای FastAPI از درخواست استخراج و اعتبارسنجی
می‌کند: type hintها به‌همراه Pydantic v2. خطاهای اعتبارسنجی به شکل پاسخ‌های `422` به سبک
FastAPI و با `loc`، `msg` و `type` برای هر فیلد نامعتبر برگردانده می‌شوند.

## تشخیص پارامترها

بدون نشانگر صریح، هر پارامتر هندلر به این شکل دسته‌بندی می‌شود:

| تعریف | منبع |
| --- | --- |
| نام پارامتر در الگوی مسیر آمده باشد (`/items/{item_id}`) | پارامتر مسیر |
| `BaseModel` پیدانتیک، dataclass، `TypedDict`، `dict` یا مجموعهٔ غیرساده | بدنهٔ درخواست |
| هر چیز دیگر (`int`، `str`، `float`، `bool`، `str \| None`، `Literal[...]`، …) | پارامتر query |
| مقدار پیش‌فرض `Query(...)`، `Path(...)`، `Header(...)`، `Body(...)` یا `Depends(...)` باشد | منبع صریح |

همیشه می‌توانید منبع استنتاج‌شده را با یک نشانگر بازنویسی کنید. هر دو سبک `Annotated` و
مقدار پیش‌فرض پشتیبانی می‌شوند:

=== "سبک Annotated"

    ```python
    from typing import Annotated
    from fastapi_rs import FastAPI, Query

    app = FastAPI()

    @app.get("/items")
    async def items(q: Annotated[str | None, Query(max_length=50)] = None):
        return {"q": q}
    ```

=== "سبک مقدار پیش‌فرض"

    ```python
    from fastapi_rs import FastAPI, Query

    app = FastAPI()

    @app.get("/items")
    async def items(q: str | None = Query(default=None, max_length=50)):
        return {"q": q}
    ```

## پارامترهای Query

```python
from typing import Annotated
from fastapi_rs import Query

@app.get("/search")
async def search(
    q: Annotated[str, Query(min_length=2, max_length=50, pattern=r"^[a-z0-9 ]+$")],
    page: int = 1,
    tags: Annotated[list[str], Query()] = [],
):
    return {"q": q, "page": page, "tags": tags}
```

- پارامتری که مقدار پیش‌فرض ندارد اجباری است؛ داشتن مقدار پیش‌فرض آن را اختیاری می‌کند.
- `alias="..."` کلید query را تغییر می‌دهد، مثلاً `Query(alias="item-query")`.
- محدودیت‌های فیلد Pydantic (`min_length`، `max_length`، `pattern`، `gt`، `ge`، `lt`،
  `le`، `multiple_of`، …) به طرح‌وارهٔ پارامتر منتقل می‌شوند.
- پارامترهای `list[str]` کلیدهای تکراری را می‌خوانند: `?tags=a&tags=b` → `["a", "b"]`.
  اگر کلید وجود نداشته باشد، مقدار پیش‌فرض (`[]` در بالا) استفاده می‌شود.

## پارامترهای مسیر

```python
from typing import Annotated
from fastapi_rs import Path

@app.get("/items/{item_id}")
async def get_item(item_id: Annotated[int, Path(gt=0)]):
    return {"item_id": item_id}
```

- پارامترهای مسیر همیشه اجباری هستند.
- محدودیت‌ها و aliasها دقیقاً مثل پارامترهای query کار می‌کنند.
- الگوهای مسیر از مبدل‌های FastAPI مثل `{item_id:int}` و `{file_path:path}` پشتیبانی
  می‌کنند — به [مسیریابی](routing.md) نگاه کنید.

## پارامترهای Header

```python
from typing import Annotated
from fastapi_rs import Header

@app.get("/me")
async def me(
    x_token: Annotated[str, Header()],
    user_agent: Annotated[str | None, Header()] = None,
):
    return {"token": x_token, "user_agent": user_agent}
```

- نام هدرها به بزرگی و کوچکی حروف حساس نیست و به‌صورت پیش‌فرض زیرخط‌ها به خط تیره تبدیل
  می‌شوند (`x_token` هدر `x-token` را می‌خواند). برای خواندن هدری با زیرخط از
  `Header(convert_underscores=False)` و برای نام صریح از `Header(alias="x-custom")`
  استفاده کنید.
- نبودن هدر اجباری خطای `422` با `loc: ["header", ...]` تولید می‌کند.

## بدنهٔ درخواست

### یک مدل Pydantic

```python
from fastapi_rs import BaseModel

class Item(BaseModel):
    name: str
    price: float

@app.post("/items")
async def create_item(item: Item):
    return item
```

بدنهٔ درخواست به‌صورت JSON تجزیه و بر اساس `Item` اعتبارسنجی می‌شود. JSON نامعتبر با
`loc: ["body"]` و `type: "json_invalid"` گزارش می‌شود؛ فیلدهای نامعتبر یا جاافتاده به
فیلد دقیق اشاره می‌کنند، مثلاً `loc: ["body", "price"]`.

### جاسازی بدنه

به‌صورت پیش‌فرض فیلدهای مدل در سطح بالای بدنهٔ JSON قرار می‌گیرند. با `Body(embed=True)`
مدل زیر نام پارامتر قرار می‌گیرد:

```python
from typing import Annotated
from fastapi_rs import Body

@app.post("/items-embed")
async def create_embed(item: Annotated[Item, Body(embed=True)]):
    return {"received": item}
```

بدنهٔ درخواست: `{"item": {"name": "x", "price": 1}}`.

### چند پارامتر بدنه

وقتی هندلر بیش از یک پارامتر بدنه داشته باشد، هر کدام به‌صورت خودکار زیر نام خودش قرار
می‌گیرد:

```python
from fastapi_rs import Body

@app.post("/multi-body")
async def multi_body(item: Item, extra: str = Body(...)):
    return {"item": item, "extra": extra}
```

بدنهٔ درخواست: `{"item": {"name": "a", "price": 2}, "extra": "yes"}`.

### بدنه‌های ساده

پارامتر بدنه‌ای که مدل نیست را می‌توان صریح مشخص کرد، مثلاً `payload: dict = Body(...)` یا
`extra: str = Body(...)`.

!!! note "محدودیت اندازهٔ بدنه"

    هستهٔ Rust اندازهٔ بدنهٔ درخواست را به ۱۰۰ MiB محدود می‌کند. درخواست‌های بزرگ‌تر پاسخ
    `413` با `{"detail": "Request Entity Too Large"}` می‌گیرند.

## خطاهای اعتبارسنجی

اگر هر پارامتری اعتبارسنجی را رد کند، هندلر فراخوانی نمی‌شود و سرور با وضعیت `422` پاسخ
می‌دهد:

```json
{
  "detail": [
    {
      "type": "greater_than",
      "loc": ["path", "item_id"],
      "msg": "Input should be greater than 0",
      "input": "0"
    }
  ]
}
```

برگرداندن خطاهای سفارشی با `HTTPException` در بخش
[درخواست و پاسخ](request-response.md) توضیح داده شده است.
