import threading
import time

import httpx
import pytest

from tests import app_under_test


@pytest.fixture(scope="session")
def server():
    app = app_under_test.app
    app.state.value = "hello-state"
    thread = threading.Thread(target=app.run, kwargs={"host": "127.0.0.1", "port": 0}, daemon=True)
    thread.start()
    deadline = time.time() + 15
    port = None
    while time.time() < deadline:
        port = app.port
        if port:
            try:
                httpx.get(f"http://127.0.0.1:{port}/ping", timeout=0.5)
                break
            except Exception:
                pass
        time.sleep(0.05)
    assert port, "server did not start"
    yield f"http://127.0.0.1:{port}"
    app.stop()
    thread.join(timeout=10)
    assert not thread.is_alive(), "server did not stop cleanly"
    assert app_under_test.lifespan_events == ["startup", "shutdown"], app_under_test.lifespan_events


@pytest.fixture(scope="module")
def client(server):
    with httpx.Client(base_url=server, timeout=10) as c:
        yield c
