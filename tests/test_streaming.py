import time

import httpx

from tests import app_under_test as t


def _wait_for(predicate, timeout=2.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def test_streaming_chunks_incrementally(client):
    t.stream_events.clear()
    start = time.monotonic()
    with client.stream("GET", "/stream") as r:
        headers_at = time.monotonic() - start
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/plain")
        assert r.headers["x-middleware"] == "on"
        assert "content-length" not in r.headers
        parts = list(r.iter_raw())
        end = time.monotonic() - start
    assert b"".join(parts) == b"chunk-0\nchunk-1\nchunk-2\n"
    # Headers were sent before the generator finished producing chunks.
    assert end - headers_at >= 0.05, (headers_at, end)
    # Generator dependency teardown runs after the stream is fully consumed.
    assert _wait_for(lambda: "close" in t.stream_events)
    assert t.stream_events == ["open", "chunk-0", "chunk-1", "chunk-2", "done", "close"]


def test_streaming_sync_iterable(client):
    with client.stream("GET", "/stream-sync") as r:
        assert r.status_code == 200
        assert r.headers["content-type"] == "application/octet-stream"
        assert b"".join(r.iter_raw()) == b"abc"


def test_streaming_sse(client):
    with client.stream("GET", "/stream-sse") as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        assert r.headers["cache-control"] == "no-cache"
        assert r.headers["x-accel-buffering"] == "no"
        body = "".join(r.iter_text())
    assert body == "data: 0\n\ndata: 1\n\ndata: 2\n\n"
