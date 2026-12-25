import os
import re
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_ready(port: int, timeout: float = 15.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = httpx.get(f"http://127.0.0.1:{port}/ping", timeout=0.5)
            if r.status_code == 200 and r.json() == {"pong": True}:
                return
        except Exception:
            pass
        time.sleep(0.1)
    raise AssertionError("multi-worker server did not start")


def _start_workers(port: int, workers: int = 4) -> subprocess.Popen:
    env = {
        **os.environ,
        "PYTHONPATH": str(ROOT),
        "PORT": str(port),
        "WORKERS": str(workers),
    }
    return subprocess.Popen(
        [sys.executable, "tests/worker_app.py"],
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def test_multi_worker_distribution_and_shutdown():
    port = _free_port()
    proc = _start_workers(port, 4)
    try:
        _wait_ready(port)
        pids: set[int] = set()
        with httpx.Client(timeout=5.0) as c:
            for _ in range(200):
                r = c.get(f"http://127.0.0.1:{port}/pid", headers={"Connection": "close"})
                assert r.status_code == 200
                pids.add(r.json()["pid"])
        assert len(pids) >= 2, f"requests were not distributed across workers: {pids}"
        assert os.getpid() not in pids

        proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=10) == 0
        with socket.socket() as s:
            s.settimeout(0.5)
            assert s.connect_ex(("127.0.0.1", port)) != 0, "port still open after shutdown"
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def test_websocket_works_under_workers():
    from websockets.sync.client import connect

    port = _free_port()
    proc = _start_workers(port, 2)
    try:
        _wait_ready(port)
        ws_url = f"ws://127.0.0.1:{port}/ws/pid"
        pids: set[int] = set()
        for _ in range(10):
            with connect(ws_url, open_timeout=5) as ws:
                pids.add(int(ws.recv(timeout=5)))
                ws.send("hello")
                assert ws.recv(timeout=5) == "echo:hello"
        assert pids and os.getpid() not in pids

        proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=10) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def test_multi_worker_port_zero_is_resolved():
    proc = _start_workers(0, 2)
    try:
        assert proc.stdout is not None
        line = proc.stdout.readline()
        m = re.search(r"http://127\.0\.0\.1:(\d+)", line)
        assert m, f"unexpected startup line: {line!r}"
        port = int(m.group(1))
        assert port > 0
        _wait_ready(port)

        proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=10) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
