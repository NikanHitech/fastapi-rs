# Benchmark notes (phase 1 baseline)

Machine: Apple M4 Pro, 12 cores, macOS, release build (`maturin develop --release`),
client `ab -k` (ApacheBench, keep-alive), `-n 30000 -c 100`.

| Endpoint | fastapi-rs | FastAPI + uvicorn |
| --- | --- | --- |
| `GET /ping` | ~40,000 req/s | ~9,200 req/s |
| `GET /items/5?q=x` (path int + query validation) | ~39,900 req/s | ~7,900 req/s |

Reproduce:

```bash
.venv/bin/python bench/fastapi_rs_app.py &
.venv/bin/python -m uvicorn fastapi_app:app --host 127.0.0.1 --port 8012 --app-dir bench &
ab -k -q -n 30000 -c 100 http://127.0.0.1:8011/ping
ab -k -q -n 30000 -c 100 http://127.0.0.1:8012/ping
```

Note: `ab` is single-threaded client, so absolute numbers are client-bound; the
ratio is the useful signal here.
