"""Response classes. Serialization is done with pydantic-core (Rust)."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel
from pydantic_core import to_json


def _json_fallback(obj: Any) -> Any:
    if isinstance(obj, BaseModel):
        return obj.model_dump(mode="json")
    if isinstance(obj, (set, frozenset)):
        return list(obj)
    if isinstance(obj, (bytes, bytearray, memoryview)):
        return bytes(obj).decode("utf-8", "replace")
    if isinstance(obj, BaseException):
        return str(obj)
    try:
        return str(obj)
    except Exception:
        return None


def dumps_json(obj: Any) -> bytes:
    return to_json(obj, fallback=_json_fallback)


# Shared immutable header list for the JSON fast path (Rust only reads it).
_JSON_HEADERS: list[tuple[bytes, bytes]] = [(b"content-type", b"application/json")]


class Response:
    media_type: str | None = None
    charset: str = "utf-8"

    def __init__(
        self,
        content: Any = b"",
        status_code: int = 200,
        headers: dict[str, str] | None = None,
        media_type: str | None = None,
    ) -> None:
        if content is None:
            body = b""
        elif isinstance(content, str):
            body = content.encode(self.charset)
        elif isinstance(content, (bytes, bytearray, memoryview)):
            body = bytes(content)
        else:
            raise TypeError("Response content must be str or bytes")
        self.body: bytes = body
        self.status_code: int = int(status_code)
        self.media_type: str | None = media_type if media_type is not None else self.media_type
        self.headers: dict[str, str] = dict(headers) if headers else {}

    def raw(self) -> tuple[int, list[tuple[bytes, bytes]], bytes]:
        headers: list[tuple[bytes, bytes]] = []
        has_ct = False
        for k, v in self.headers.items():
            lk = str(k).lower().encode("latin-1")
            if lk == b"content-type":
                has_ct = True
            headers.append((lk, str(v).encode("latin-1")))
        if not has_ct and self.media_type is not None:
            headers.append((b"content-type", self.media_type.encode("latin-1")))
        return (self.status_code, headers, self.body)

    def set_cookie(
        self,
        key: str,
        value: str = "",
        max_age: int | None = None,
        expires: int | None = None,
        path: str | None = "/",
        domain: str | None = None,
        secure: bool = False,
        httponly: bool = False,
        samesite: str | None = "lax",
    ) -> None:
        from http.cookies import SimpleCookie

        cookie = SimpleCookie()
        cookie[key] = value
        morsel = cookie[key]
        if max_age is not None:
            morsel["max-age"] = str(max_age)
        if expires is not None:
            morsel["expires"] = expires
        if path is not None:
            morsel["path"] = path
        if domain is not None:
            morsel["domain"] = domain
        if secure:
            morsel["secure"] = True
        if httponly:
            morsel["httponly"] = True
        if samesite is not None:
            morsel["samesite"] = samesite
        self.headers["set-cookie"] = morsel.OutputString()


class JSONResponse(Response):
    media_type = "application/json"

    def __init__(
        self,
        content: Any,
        status_code: int = 200,
        headers: dict[str, str] | None = None,
        media_type: str | None = None,
    ) -> None:
        super().__init__(dumps_json(content), status_code, headers, media_type or "application/json")


class PlainTextResponse(Response):
    media_type = "text/plain; charset=utf-8"


class HTMLResponse(Response):
    media_type = "text/html; charset=utf-8"


class RedirectResponse(Response):
    def __init__(
        self,
        url: str,
        status_code: int = 307,
        headers: dict[str, str] | None = None,
        media_type: str | None = None,
    ) -> None:
        hdrs = {"location": url}
        if headers:
            hdrs.update(headers)
        super().__init__(b"", status_code=status_code, headers=hdrs, media_type=media_type)


def response_from_raw(raw: tuple[int, list[tuple[bytes, bytes]], bytes]) -> Response:
    status, headers, body = raw
    if headers is _JSON_HEADERS:
        return Response(body, status_code=status, media_type="application/json")
    hdrs: dict[str, str] = {}
    media_type: str | None = None
    for k, v in headers:
        ks = k.decode("latin-1") if isinstance(k, (bytes, bytearray)) else str(k)
        vs = v.decode("latin-1") if isinstance(v, (bytes, bytearray)) else str(v)
        if ks.lower() == "content-type":
            media_type = vs
        else:
            hdrs[ks] = vs
    return Response(body, status_code=status, headers=hdrs, media_type=media_type)
