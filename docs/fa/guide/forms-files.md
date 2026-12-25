# فرم‌ها، فایل‌ها و کوکی‌ها

`fastapi-rs` ارسال فرم‌های HTML، آپلود فایل و پارامترهای کوکی را با همان سبک نشانگرهای
FastAPI پشتیبانی می‌کند: `Form(...)`، `File(...)`، `UploadFile` و `Cookie(...)`. بدنه‌های
فرم و multipart وقتی هر پارامتر `Form`/`File` تعریف شود تجزیه می‌شوند و فیلدهای سادهٔ فرم
مثل بدنه‌های JSON توسط Pydantic v2 اعتبارسنجی می‌شوند.

## فیلدهای فرم

```python
from typing import Annotated
from fastapi_rs import FastAPI, Form

app = FastAPI()

@app.post("/login")
async def login(
    username: Annotated[str, Form()],
    password: Annotated[str, Form(min_length=8)],
    remember: bool = Form(False),
):
    return {"username": username, "remember": remember}
```

- هم با `application/x-www-form-urlencoded` و هم با `multipart/form-data` کار می‌کند.
- نوع‌ها توسط Pydantic اعتبارسنجی و تبدیل می‌شوند: `age: int = Form(...)` مقدار `"30"`
  را به `30` تبدیل می‌کند و مقدار نامعتبر خطای `422` با `loc: ["body", "age"]` می‌دهد.
- `Form(alias="user-name")` نام فیلد را عوض می‌کند؛ مقدار پیش‌فرض فیلد را اختیاری می‌کند.
- `list[str]` فیلدهای تکراری با نام یکسان را می‌پذیرد. هر دو سبک `Annotated` و مقدار
  پیش‌فرض پشتیبانی می‌شوند.
- `Form`/`File` فقط در هندلرهای مسیر مجاز است؛ ترکیب پارامترهای بدنهٔ JSON با
  `Form`/`File` در یک اندپوینت در زمان راه‌اندازی `TypeError` می‌دهد.

## آپلود فایل

```python
from fastapi_rs import FastAPI, File, Form, UploadFile

app = FastAPI()

@app.post("/upload")
async def upload(
    file: UploadFile = File(...),
    note: str = Form(""),
):
    content = await file.read()
    return {
        "filename": file.filename,
        "content_type": file.content_type,
        "size": file.size,
        "note": note,
        "text": content.decode(),
    }
```

`UploadFile` این اعضا را دارد:

| عضو | توضیح |
| --- | --- |
| `filename` | نام فایل آپلودشده |
| `content_type` | نوع محتوای بخش (مثلاً `text/plain`) |
| `headers` | هدرهای همان بخش (`Headers`، با `.get` بدون حساسیت به بزرگی و کوچکی حروف) |
| `size` | اندازهٔ فایل به بایت |
| `file` | بافر `io.BytesIO` زیرین |
| `await read(size=-1)` | خواندن بایت از موقعیت فعلی |
| `await write(data)` | نوشتن بایت در بافر |
| `await seek(offset)` | جابه‌جایی موقعیت خواندن/نوشتن |
| `await close()` | بستن بافر (پایان درخواست هم به‌صورت خودکار انجام می‌شود) |

### بایت خام، چند فایل و فایل اختیاری

```python
from typing import Annotated
from fastapi_rs import File, UploadFile

@app.post("/upload-bytes")
async def upload_bytes(data: Annotated[bytes, File()]):
    return {"size": len(data)}

@app.post("/upload-many")
async def upload_many(files: list[UploadFile] = File(...)):
    return {"names": [f.filename for f in files]}

@app.post("/upload-optional")
async def upload_optional(file: UploadFile | None = File(None)):
    return {"filename": file.filename if file else None}
```

- `bytes` (یا `list[bytes]`) محتوای خام فایل را به‌جای `UploadFile` برمی‌گرداند.
- فیلد یا فایل اجباریِ جاافتاده خطای `422` با `loc: ["body", "<name>"]` می‌دهد.
- فایل‌ها در حافظه نگه داشته می‌شوند و پس از پایان درخواست (یا پایان پاسخ استریم) آزاد
  می‌شوند. محدودیت معمول ۱۰۰ MiB برای بدنهٔ درخواست اعمال می‌شود.

## پارامترهای کوکی

```python
from typing import Annotated
from fastapi_rs import Cookie

@app.get("/cookie")
async def read_cookie(session: Annotated[str | None, Cookie()] = None):
    return {"session": session}
```

- `Cookie(alias="...")` نام کوکی را عوض می‌کند؛ مقدار پیش‌فرض آن را اختیاری می‌کند.
- کوکی اجباریِ جاافتاده خطای `422` با `loc: ["cookie", "<name>"]` می‌دهد.
- همهٔ کوکی‌ها را می‌توانید با `request.cookies` هم دید.

## OpenAPI

پارامترهای `Form` و `File` در بدنهٔ درخواست به‌صورت `application/x-www-form-urlencoded`
(فقط فرم) یا `multipart/form-data` (وقتی فایلی وجود دارد) مستند می‌شوند؛ برای فایل‌ها
`format: "binary"` و برای `list[UploadFile]` آرایه‌ای از رشته‌های باینری ثبت می‌شود.
پارامترهای `Cookie` با `"in": "cookie"` نمایش داده می‌شوند و به‌صورت خودکار در
`/openapi.json`، `/docs` و `/redoc` دیده می‌شوند.
