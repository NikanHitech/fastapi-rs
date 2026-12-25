import asyncio
import json

import pytest
import websockets
from websockets.exceptions import ConnectionClosed


def _url(server: str, path: str) -> str:
    return server.replace("http://", "ws://") + path


def test_ws_echo_json_metadata_depends_and_close(server):
    async def run():
        uri = _url(server, "/ws/echo/abc?token=t1&user=bob")
        async with websockets.connect(uri) as ws:
            hello = json.loads(await ws.recv())
            assert hello == {"client_id": "abc", "token": "t1", "user": "bob"}
            await ws.send("hello")
            assert await ws.recv() == "abc:hello"
            await ws.send("world")
            assert await ws.recv() == "abc:world"

    asyncio.run(run())


def test_ws_json_iterator(server):
    async def run():
        async with websockets.connect(_url(server, "/ws/json")) as ws:
            await ws.send(json.dumps({"a": 1, "b": [1, 2]}))
            assert json.loads(await ws.recv()) == {"echo": {"a": 1, "b": [1, 2]}}
            await ws.send(json.dumps([1, 2, 3]))
            assert json.loads(await ws.recv()) == {"echo": [1, 2, 3]}

    asyncio.run(run())


def test_ws_binary_echo(server):
    async def run():
        async with websockets.connect(_url(server, "/ws/bytes")) as ws:
            await ws.send(b"\x00\x01hello")
            assert await ws.recv() == b"bin:\x00\x01hello"

    asyncio.run(run())


def test_ws_header_dependency_and_validation(server):
    async def run_ok():
        headers = {"x-token": "secret"}
        async with websockets.connect(_url(server, "/ws/secure"), additional_headers=headers) as ws:
            assert await ws.recv() == "ok:secret"

    asyncio.run(run_ok())

    async def run_ok_typed():
        async with websockets.connect(_url(server, "/ws/typed?n=21")) as ws:
            assert await ws.recv() == "42"

    asyncio.run(run_ok_typed())

    async def run_missing_header():
        async with websockets.connect(_url(server, "/ws/secure")) as ws:
            with pytest.raises(ConnectionClosed) as exc_info:
                await ws.recv()
            assert exc_info.value.rcvd is not None
            assert exc_info.value.rcvd.code == 1008

    asyncio.run(run_missing_header())

    async def run_invalid_query():
        async with websockets.connect(_url(server, "/ws/typed?n=abc")) as ws:
            with pytest.raises(ConnectionClosed) as exc_info:
                await ws.recv()
            assert exc_info.value.rcvd.code == 1008

    asyncio.run(run_invalid_query())


def test_ws_server_initiated_close_code_and_reason(server):
    async def run():
        async with websockets.connect(_url(server, "/ws/close")) as ws:
            assert await ws.recv() == "going away"
            with pytest.raises(ConnectionClosed) as exc_info:
                await ws.recv()
            frame = exc_info.value.rcvd
            assert frame.code == 4001
            assert frame.reason == "bye"

    asyncio.run(run())


def test_ws_router_prefix(server):
    async def run():
        async with websockets.connect(_url(server, "/wsapi/ping")) as ws:
            assert await ws.recv() == "router-pong"

    asyncio.run(run())


def test_ws_plain_http_request_to_ws_path_rejected(server):
    import httpx

    r = httpx.get(server + "/ws/echo/abc")
    assert r.status_code in (400, 426)
