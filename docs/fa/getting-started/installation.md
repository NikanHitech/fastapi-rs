# نصب

## نصب از PyPI

`fastapi-rs` روی [PyPI](https://pypi.org/project/fastapi-rs/) با wheelهای آماده منتشر
می‌شود؛ بنابراین برای نصب معمولی نیازی به ابزار Rust ندارید.

پیش‌نیازها:

- **Python ≥ 3.11** (CPython)
- `pydantic>=2.7` — به‌صورت خودکار نصب می‌شود
- Linux یا macOS برای حالت چندکارگری (وقتی `workers > 1` باشد از `fork` استفاده می‌شود)

wheelهای آماده برای این پلتفرم‌ها موجود است:

| پلتفرم | معماری‌ها |
| --- | --- |
| Linux (manylinux) | x86_64، aarch64 |
| macOS | x86_64 (Intel)، arm64 (Apple Silicon) |
| Windows | x86_64 |

یک محیط مجازی بسازید و بسته را نصب کنید:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

python -m pip install --upgrade pip
pip install fastapi-rs
```

برای بررسی نصب:

```bash
python -c "import fastapi_rs; print(fastapi_rs.__version__)"
```

wheelها با ABI رابط `abi3-py311` در PyO3 ساخته می‌شوند، پس یک wheel روی CPython
3.11، 3.12، 3.13 و نسخه‌های جدیدتر کار می‌کند.

دستورهای رایج:

```bash
pip install "fastapi-rs==0.2.0"   # نصب نسخهٔ مشخص
pip install --upgrade fastapi-rs  # به‌روزرسانی
pip uninstall fastapi-rs          # حذف
```

!!! note "برای پلتفرم شما wheel نیست؟"

    اگر pip برای سیستم‌عامل یا معماری شما wheel پیدا نکند، از بستهٔ سورس استفاده می‌کند و
    افزونهٔ Rust را به‌صورت محلی می‌سازد — ابزارهای لازم را در بخش
    [ساخت از سورس](#build-from-source) ببینید. می‌توانید پروژه را از کلون هم با
    `pip install .` بسازید.

## ساخت از سورس {: #build-from-source }

پیش‌نیازها:

- Python ≥ 3.11
- ابزار Rust (stable) — با [rustup](https://rustup.rs) نصب کنید
- [maturin](https://maturin.rs) — برای ساخت و نصب افزونهٔ Rust

```bash
git clone https://github.com/NikanHitech/fastapi-rs.git
cd fastapi-rs

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

python -m pip install --upgrade pip maturin "pydantic>=2.7"
# optional: test and benchmark dependencies
python -m pip install pytest httpx websockets

maturin develop --release
```

دستور `maturin develop --release` هستهٔ Rust را در حالت release کامپایل می‌کند و
`fastapi_rs` را در محیط مجازی فعال نصب می‌کند.

برای بررسی نصب:

```bash
python -c "import fastapi_rs; print(fastapi_rs.__version__)"
```

!!! tip "آینهٔ Crates.io"

    اگر `static.crates.io` در شبکهٔ شما در دسترس نیست، یک آینهٔ crates.io در فایل
    `.cargo/config.toml` اضافه کنید (این فایل عمداً در `.gitignore` قرار دارد).

## اجرای اپ نمونه

```bash
python examples/basic.py
```

اپ نمونه روی `http://127.0.0.1:8015` گوش می‌دهد:

- مستندات تعاملی: <http://127.0.0.1:8015/docs>
- ReDoc: <http://127.0.0.1:8015/redoc>
- طرح‌وارهٔ OpenAPI: <http://127.0.0.1:8015/openapi.json>

## اجرای تست‌ها

```bash
PYTHONPATH=. pytest tests -q
```

## سایت مستندات

مستنداتی که می‌خوانید با [MkDocs Material](https://squidfunk.github.io/mkdocs-material/) و
افزونهٔ [mkdocs-static-i18n](https://ultrabug.github.io/mkdocs-static-i18n/) ساخته شده است؛
انگلیسی زبان پیش‌فرض است و ترجمهٔ فارسی زیر مسیر `/fa/` قرار دارد.

```bash
python -m pip install -r requirements-docs.txt
mkdocs serve          # live preview at http://127.0.0.1:8000/fastapi-rs/
mkdocs build --strict # production build into ./site
```

ورک‌فلوی `.github/workflows/docs.yml` با هر push به شاخهٔ `main` که مستندات را تغییر دهد،
سایت را می‌سازد و روی GitHub Pages منتشر می‌کند. برای فعال‌سازی، در مخزن به
**Settings → Pages** بروید و **Source** را روی **GitHub Actions** بگذارید.

راهنمای انتشار نسخه‌های جدید روی PyPI در فایل
[`RELEASING.md`](https://github.com/NikanHitech/fastapi-rs/blob/main/RELEASING.md)
قرار دارد.
