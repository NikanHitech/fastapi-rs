# Benchmarks

All numbers below were measured on an **Apple M4 Pro** (12 cores, macOS) with a release
build (`maturin develop --release`), comparing `fastapi-rs` against FastAPI + uvicorn.

## Single client

`ab -k -n 30000 -c 100` (one `ab` process, 100 keep-alive connections):

| Endpoint | fastapi-rs (1 worker) | FastAPI + uvicorn (1 worker) |
| --- | --- | --- |
| `GET /ping` | ~40,000 req/s | ~9,200 req/s |
| `GET /items/5?q=x` (path int + query validation) | ~39,900 req/s | ~7,900 req/s |

## Multi-worker scaling

`GET /ping`, 4 parallel `ab -k -n 15000 -c 25` processes (100 concurrent keep-alive
connections in total):

| fastapi-rs workers | Aggregate req/s | Failed requests |
| --- | --- | --- |
| 1 | ~40,200 | 0 |
| 2 | ~60,500 | 0 |
| 4 | ~78,300 | 0 |

!!! note "Reading the numbers"

    `ab` is single-threaded, so a single `ab` client plateaus at what one process can
    drive (~40k req/s on this machine). That is why scaling beyond one worker is measured
    with four parallel clients.

## Reproduce

Single client comparison:

```bash
# start fastapi-rs benchmark app on :8011
.venv/bin/python bench/fastapi_rs_app.py &

# start FastAPI + uvicorn benchmark app on :8012
.venv/bin/python -m uvicorn fastapi_app:app --host 127.0.0.1 --port 8012 --app-dir bench &

ab -k -q -n 30000 -c 100 http://127.0.0.1:8011/ping
ab -k -q -n 30000 -c 100 http://127.0.0.1:8012/ping
```

Multi-worker scaling:

```bash
PYTHONPATH=. WORKERS=4 .venv/bin/python bench/fastapi_rs_app.py &

for c in 1 2 3 4; do
  ab -k -q -n 15000 -c 25 http://127.0.0.1:8011/ping > /tmp/ab_${c}.txt &
done
wait
grep -h "Requests per second" /tmp/ab_*.txt | awk '{s+=$4} END {printf "%.0f\n", s}'
```

The benchmark apps live in [`bench/`](https://github.com/NikanHitech/fastapi-rs/tree/main/bench).
