# Streaming & SSE

`StreamingResponse` sends the response body incrementally as an async (or sync) generator
produces chunks. Headers are sent immediately and every chunk is flushed to the client as
soon as it is yielded, so the whole body never needs to be buffered in memory.

## StreamingResponse

```python
import asyncio
from fastapi_rs import FastAPI, StreamingResponse

app = FastAPI()

@app.get("/stream")
async def stream():
    async def gen():
        for i in range(5):
            yield f"chunk {i}\n"
            await asyncio.sleep(0.5)

    return StreamingResponse(gen(), media_type="text/plain")
```

```python
StreamingResponse(
    content,              # async iterable or sync iterable of str / bytes
    status_code=200,
    headers=None,
    media_type=None,
)
```

- Each `yield` (or item of a sync iterable) becomes one streamed chunk. Chunks may be
  `str` (UTF-8 encoded) or `bytes`.
- No `Content-Length` header is sent; the body uses chunked transfer encoding on HTTP/1.1
  and DATA frames on HTTP/2.
- Returning a `StreamingResponse` bypasses `response_model`, like any other `Response`.
- Status code and headers are decided before the first chunk. If the generator raises
  after streaming has started, the connection is closed and the partial body ends.
- If the client disconnects, the generator is closed (`aclose`/`close` is called) and no
  more chunks are produced.
- Dependency teardown (`yield` dependencies) runs **after the stream finishes**, not
  before the body is sent.
- Streaming responses work with `@app.middleware("http")`; middleware can inspect or
  modify status and headers before the stream starts.

## Server-Sent Events (SSE)

Set `media_type="text/event-stream"` and yield formatted events:

```python
import asyncio
import json
from fastapi_rs import FastAPI, StreamingResponse

app = FastAPI()

@app.get("/events")
async def events():
    async def gen():
        for i in range(10):
            payload = json.dumps({"tick": i})
            yield f"data: {payload}\n\n"
            await asyncio.sleep(1)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "cache-control": "no-cache",
            "x-accel-buffering": "no",  # disable buffering in nginx-like proxies
        },
    )
```

Test it from the terminal with `curl -N http://127.0.0.1:8000/events`. Each event is
delivered as soon as it is yielded.

!!! tip "Reverse proxies"

    If you deploy behind nginx or another proxy, disable response buffering (for nginx
    the `X-Accel-Buffering: no` header above) so clients receive chunks immediately.

## Notes

- The Python side pushes chunks into a Rust channel; chunks are buffered without
  backpressure, so keep an eye on memory if a client is much slower than the producer.
- NDJSON, large downloads and log tailing follow the same pattern — just set the
  appropriate `media_type` and yield chunks.
