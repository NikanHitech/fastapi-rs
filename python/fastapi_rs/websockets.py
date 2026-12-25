"""FastAPI-compatible WebSocket support backed by the Rust (axum) core."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any, AsyncIterator

from pydantic_core import from_json

from .requests import Request
from .responses import dumps_json

CONNECTING = "CONNECTING"
CONNECTED = "CONNECTED"
DISCONNECTED = "DISCONNECTED"


class WebSocketDisconnect(Exception):
    def __init__(self, code: int = 1000, reason: str | None = None) -> None:
        self.code = code
        self.reason = reason or ""
        super().__init__(code, reason)

    def __str__(self) -> str:
        if self.reason:
            return f"WebSocket disconnected with code {self.code}: {self.reason}"
        return f"WebSocket disconnected with code {self.code}"


class WebSocket:
    __slots__ = (
        "_native",
        "_request",
        "_loop",
        "_queue",
        "_accepted",
        "client_state",
        "application_state",
        "state",
    )

    def __init__(self, native_req: Any, native_ws: Any) -> None:
        self._native = native_ws
        self._request = Request(native_req)
        self._loop = asyncio.get_running_loop()
        self._queue: asyncio.Queue[tuple[int, Any, Any]] = asyncio.Queue()
        self._accepted = False
        self.client_state = CONNECTING
        self.application_state = CONNECTING
        self.state = SimpleNamespace()

        loop = self._loop
        queue = self._queue

        def _on_event(kind: int, a: Any = None, b: Any = None) -> None:
            try:
                loop.call_soon_threadsafe(queue.put_nowait, (kind, a, b))
            except RuntimeError:
                pass

        # Rust calls this from a tokio thread; it only schedules onto the loop.
        native_ws.set_callback(_on_event)

    # -- metadata (same surface as Request) ---------------------------------
    @property
    def headers(self):
        return self._request.headers

    @property
    def query_params(self):
        return self._request.query_params

    @property
    def path_params(self):
        return self._request.path_params

    @property
    def cookies(self):
        return self._request.cookies

    @property
    def client(self):
        return self._request.client

    @property
    def url(self):
        return self._request.url

    @property
    def method(self) -> str:
        return self._request.method

    @property
    def path(self) -> str:
        return self._request.path

    # -- handshake -----------------------------------------------------------
    async def accept(self, subprotocol: str | None = None, headers: dict[str, str] | None = None) -> None:
        if not self._accepted:
            self._accepted = True
            self.client_state = CONNECTED
            self.application_state = CONNECTED

    # -- receiving -----------------------------------------------------------
    async def receive(self) -> dict[str, Any]:
        kind, a, b = await self._queue.get()
        if kind == 1:
            self.client_state = CONNECTED
            self.application_state = CONNECTED
            return {"type": "websocket.receive", "text": a, "bytes": None}
        if kind == 2:
            self.client_state = CONNECTED
            self.application_state = CONNECTED
            return {"type": "websocket.receive", "text": None, "bytes": a}
        code = a if a is not None else 1005
        self.client_state = DISCONNECTED
        self.application_state = DISCONNECTED
        raise WebSocketDisconnect(code=code, reason=b or "")

    async def receive_text(self) -> str:
        message = await self.receive()
        text = message.get("text")
        if text is None:
            raise RuntimeError("Expected text but received bytes")
        return text

    async def receive_bytes(self) -> bytes:
        message = await self.receive()
        data = message.get("bytes")
        if data is None:
            raise RuntimeError("Expected bytes but received text")
        return data

    async def receive_json(self, mode: str = "text") -> Any:
        if mode == "text":
            text = await self.receive_text()
            return from_json(text)
        data = await self.receive_bytes()
        return from_json(data)

    # -- sending -------------------------------------------------------------
    async def send_text(self, data: str) -> None:
        self.application_state = CONNECTED
        self._native.send_text(data)

    async def send_bytes(self, data: bytes) -> None:
        self.application_state = CONNECTED
        self._native.send_bytes(bytes(data))

    async def send_json(self, data: Any, mode: str = "text") -> None:
        raw = dumps_json(data)
        if mode == "text":
            await self.send_text(raw.decode("utf-8"))
        else:
            await self.send_bytes(raw)

    async def ping(self, data: bytes | None = None) -> None:
        self._native.ping(bytes(data) if data is not None else b"")

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        if self.client_state == DISCONNECTED and self.application_state == DISCONNECTED:
            return
        self.client_state = DISCONNECTED
        self.application_state = DISCONNECTED
        try:
            self._native.close(int(code), reason or "")
        except RuntimeError:
            pass

    # -- iterators -----------------------------------------------------------
    async def iter_text(self) -> AsyncIterator[str]:
        try:
            while True:
                yield await self.receive_text()
        except WebSocketDisconnect:
            return

    async def iter_bytes(self) -> AsyncIterator[bytes]:
        try:
            while True:
                yield await self.receive_bytes()
        except WebSocketDisconnect:
            return

    async def iter_json(self) -> AsyncIterator[Any]:
        try:
            while True:
                yield await self.receive_json()
        except WebSocketDisconnect:
            return
