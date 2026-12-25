import threading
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


def test_background_tasks_run_after_handler(client):
    t.bg_events.clear()
    r = client.get("/background")
    assert r.status_code == 200
    assert r.json() == {"ok": True}
    assert _wait_for(lambda: len(t.bg_events) == 2)
    assert t.bg_events == ["sync:a", "async:b"]


def test_background_tasks_with_streaming(client):
    t.bg_events.clear()
    with client.stream("GET", "/background-stream") as r:
        assert b"".join(r.iter_raw()) == b"onetwo"
    assert _wait_for(lambda: "async:stream" in t.bg_events)
    assert t.bg_events == ["stream-start", "async:stream"]


def test_custom_exception_handler(client):
    r = client.get("/custom-error")
    assert r.status_code == 418
    assert r.json() == {"error": "E42", "message": "boom", "path": "/custom-error"}
    assert r.headers["x-middleware"] == "on"


def test_http_exception_handler_by_status_code(client):
    r = client.get("/teapot")
    assert r.status_code == 418
    assert r.json() == {"teapot": "short and stout", "custom": True}
    assert r.headers["x-custom-handler"] == "yes"
    assert r.headers["x-middleware"] == "on"


def test_custom_validation_exception_handler():
    from fastapi_rs import FastAPI, JSONResponse, Query, RequestValidationError

    app = FastAPI()
    seen: dict[str, str] = {}

    @app.exception_handler(RequestValidationError)
    async def on_validation_error(request, exc):
        seen["method"] = request.method
        seen["path"] = request.path
        return JSONResponse(
            {"errors": exc.errors(), "handler": "custom"},
            status_code=400,
        )

    @app.get("/items")
    async def items(q: int = Query(...)):
        return {"q": q}

    thread = threading.Thread(target=app.run, kwargs={"host": "127.0.0.1", "port": 0}, daemon=True)
    thread.start()
    try:
        deadline = time.time() + 10
        port = None
        while time.time() < deadline:
            port = app.port
            if port:
                try:
                    httpx.get(f"http://127.0.0.1:{port}/items?q=1", timeout=0.5)
                    break
                except Exception:
                    pass
            time.sleep(0.05)
        assert port
        r = httpx.get(f"http://127.0.0.1:{port}/items?q=abc")
        assert r.status_code == 400
        data = r.json()
        assert data["handler"] == "custom"
        assert data["errors"][0]["loc"] == ["query", "q"]
        assert seen == {"method": "GET", "path": "/items"}
    finally:
        app.stop()
        thread.join(timeout=10)
