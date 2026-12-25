# Benchmark notes

Machine: Apple M4 Pro, 12 cores, macOS, release build (`maturin develop --release`).

## Single client (`ab -k`, one process, `-n 30000 -c 100`)

| Endpoint | fastapi-rs (1 worker) | FastAPI + uvicorn |
| --- | --- | --- |
| `GET /ping` | ~40,000 req/s | ~9,200 req/s |
| `GET /items/5?q=x` (path int + query validation) | ~39,900 req/s | ~7,900 req/s |

## Multi-worker scaling (`GET /ping`, 4 parallel `ab -k -n 15000 -c 25` clients = 100 concurrent connections)

| fastapi-rs workers | Aggregate req/s | Failed requests |
| --- | --- | --- |
| 1 | ~40,200 | 0 |
| 2 | ~60,500 | 0 |
| 4 | ~78,300 | 0 |

Reproduce (single client):

```bash
.venv/bin/python bench/fastapi_rs_app.py &
.venv/bin/python -m uvicorn fastapi_app:app --host 127.0.0.1 --port 8012 --app-dir bench &
ab -k -q -n 30000 -c 100 http://127.0.0.1:8011/ping
ab -k -q -n 30000 -c 100 http://127.0.0.1:8012/ping
```

Reproduce multi-worker scaling:

```bash
PYTHONPATH=. WORKERS=4 .venv/bin/python bench/fastapi_rs_app.py &
# then run 4 parallel clients and sum "Requests per second":
for c in 1 2 3 4; do ab -k -q -n 15000 -c 25 http://127.0.0.1:8011/ping > /tmp/ab_${c}.txt & done
wait
grep -h "Requests per second" /tmp/ab_*.txt | awk '{s+=$4} END {printf "%.0f\n", s}'
```

Note: `ab` is single-threaded, so single-client numbers plateau at what one
`ab` process can drive (~40k on this machine); use multiple parallel clients
to measure scaling beyond that.
