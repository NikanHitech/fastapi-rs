# Multi-worker mode

Pass `workers=N` to `app.run()` to start `N` worker processes that share one listening
socket:

```python
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, workers=4)
```

## How it works

1. The parent process binds **one** listening socket (`_core.bind_socket`).
2. It forks `N` workers (`multiprocessing` with the `fork` start method).
3. Each worker inherits the listening socket file descriptor and accepts connections
   from the same kernel queue (pre-fork model, like gunicorn/uvicorn).
4. Every worker has its own asyncio event loop, Rust tokio runtime and sync thread pool,
   so Python handlers and Rust I/O use multiple CPU cores.

```text
               ┌─────────────────────────┐
  clients ───▶ │ shared listening socket │
               └───────────┬─────────────┘
              ┌────────────┼────────────┐
              ▼            ▼            ▼
          worker 0     worker 1     worker 2   (own loop + Rust runtime)
```

## Signals and shutdown

- `SIGINT` and `SIGTERM` are forwarded to workers; every worker shuts down gracefully
  (closes its listener and runs lifespan shutdown).
- If a worker exits unexpectedly, the parent logs the failure, stops the remaining
  workers and raises `RuntimeError` with the worker's exit code.
- Workers terminate together with the parent.

## Port 0

With `port=0` the parent picks a free port before forking and prints the actual bound
port:

```text
INFO:     fastapi-rs (Rust core) running with 2 workers on http://127.0.0.1:54321
```

## Things to know

- **Requires `fork`** — Linux and macOS only. On platforms without `fork` (Windows),
  `workers > 1` raises `RuntimeError`.
- **Per-worker state** — `lifespan` runs once per worker process, and in-memory state
  (caches, dicts, counters) is **not** shared between workers. Use Redis, a database or
  another shared store for cross-worker state.
- **WebSockets work** under multi-worker mode; each connection is handled by one worker.
- `workers=1` (the default) runs in-process with a single Rust server and asyncio loop.

## Scaling

On an Apple M4 Pro, aggregating 4 parallel `ab -k -n 15000 -c 25` clients (100 concurrent
keep-alive connections) against `GET /ping`:

| Workers | Aggregate req/s |
| --- | --- |
| 1 | ~40,200 |
| 2 | ~60,500 |
| 4 | ~78,300 |

See [Benchmarks](../performance/benchmarks.md) for methodology and reproduction steps.
