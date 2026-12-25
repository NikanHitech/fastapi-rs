# بنچمارک‌ها

همهٔ اعداد زیر روی یک **Apple M4 Pro** (۱۲ هسته، macOS) با بیلد release
(`maturin develop --release`) اندازه‌گیری شده‌اند و `fastapi-rs` را با FastAPI + uvicorn
مقایسه می‌کنند.

## تک‌کلاینت

`ab -k -n 30000 -c 100` (یک پروسهٔ `ab`، ۱۰۰ اتصال keep-alive):

| اندپوینت | fastapi-rs (۱ کارگر) | FastAPI + uvicorn (۱ کارگر) |
| --- | --- | --- |
| `GET /ping` | ~40,000 درخواست بر ثانیه | ~9,200 درخواست بر ثانیه |
| `GET /items/5?q=x` (مسیر int + اعتبارسنجی query) | ~39,900 درخواست بر ثانیه | ~7,900 درخواست بر ثانیه |

## مقیاس‌پذیری چندکارگری

`GET /ping`، ۴ پروسهٔ موازی `ab -k -n 15000 -c 25` (در مجموع ۱۰۰ اتصال keep-alive
هم‌زمان):

| کارگرهای fastapi-rs | توان عبوری تجمعی | درخواست‌های ناموفق |
| --- | --- | --- |
| ۱ | ~40,200 درخواست بر ثانیه | ۰ |
| ۲ | ~60,500 درخواست بر ثانیه | ۰ |
| ۴ | ~78,300 درخواست بر ثانیه | ۰ |

!!! note "نحوهٔ خواندن اعداد"

    ابزار `ab` تک‌رشته‌ای است؛ بنابراین یک کلاینت `ab` روی حداکثر توان یک پروسه اشباع
    می‌شود (~۴۰ هزار درخواست بر ثانیه روی این دستگاه). به همین دلیل مقیاس‌پذیری بیش از
    یک کارگر با چهار کلاینت موازی اندازه‌گیری شده است.

## بازتولید

مقایسهٔ تک‌کلاینت:

```bash
# start fastapi-rs benchmark app on :8011
.venv/bin/python bench/fastapi_rs_app.py &

# start FastAPI + uvicorn benchmark app on :8012
.venv/bin/python -m uvicorn fastapi_app:app --host 127.0.0.1 --port 8012 --app-dir bench &

ab -k -q -n 30000 -c 100 http://127.0.0.1:8011/ping
ab -k -q -n 30000 -c 100 http://127.0.0.1:8012/ping
```

مقیاس‌پذیری چندکارگری:

```bash
PYTHONPATH=. WORKERS=4 .venv/bin/python bench/fastapi_rs_app.py &

for c in 1 2 3 4; do
  ab -k -q -n 15000 -c 25 http://127.0.0.1:8011/ping > /tmp/ab_${c}.txt &
done
wait
grep -h "Requests per second" /tmp/ab_*.txt | awk '{s+=$4} END {printf "%.0f\n", s}'
```

اپ‌های بنچمارک در پوشهٔ
[`bench/`](https://github.com/NikanHitech/fastapi-rs/tree/main/bench) قرار دارند.
