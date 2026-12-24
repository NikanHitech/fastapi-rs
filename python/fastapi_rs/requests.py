"""Lightweight Request wrapper around the Rust NativeRequest object."""
from __future__ import annotations

from http.cookies import SimpleCookie
from types import SimpleNamespace
from typing import Any

from pydantic_core import from_json

_UNSET = object()


class Address:
    __slots__ = ("host", "port")

    def __init__(self, host: str | None, port: int | None) -> None:
        self.host = host
        self.port = port

    def __repr__(self) -> str:
        return f"Address(host={self.host!r}, port={self.port!r})"


class Headers:
    __slots__ = ("_dict", "_raw")

    def __init__(self, items: list[tuple[str, str]]) -> None:
        self._raw = items
        d: dict[str, str] = {}
        for k, v in items:
            d[k.lower()] = v
        self._dict = d

    def __getitem__(self, key: str) -> str:
        return self._dict[key.lower()]

    def get(self, key: str, default: Any = None) -> Any:
        return self._dict.get(key.lower(), default)

    def __contains__(self, key: str) -> bool:
        return key.lower() in self._dict

    def __iter__(self):
        return iter(self._dict)

    def __len__(self) -> int:
        return len(self._dict)

    def keys(self):
        return self._dict.keys()

    def values(self):
        return self._dict.values()

    def items(self):
        return self._dict.items()

    @property
    def raw(self) -> list[tuple[str, str]]:
        return self._raw


class QueryParams:
    __slots__ = ("_pairs", "_dict")

    def __init__(self, pairs: list[tuple[str, str]]) -> None:
        self._pairs = pairs
        d: dict[str, list[str]] = {}
        for k, v in pairs:
            lst = d.get(k)
            if lst is None:
                d[k] = [v]
            else:
                lst.append(v)
        self._dict = d

    def __getitem__(self, key: str) -> str:
        return self._dict[key][-1]

    def get(self, key: str, default: Any = None) -> Any:
        vals = self._dict.get(key)
        return vals[-1] if vals else default

    def getlist(self, key: str) -> list[str]:
        return list(self._dict.get(key, ()))

    def multi_items(self) -> list[tuple[str, str]]:
        return list(self._pairs)

    def items(self) -> list[tuple[str, str]]:
        return [(k, v[-1]) for k, v in self._dict.items()]

    def keys(self):
        return self._dict.keys()

    def __iter__(self):
        return iter(self._dict)

    def __len__(self) -> int:
        return len(self._dict)

    def __contains__(self, key: str) -> bool:
        return key in self._dict

    def __bool__(self) -> bool:
        return bool(self._dict)

    def __repr__(self) -> str:
        return f"QueryParams({self._pairs!r})"


class URL:
    __slots__ = ("scheme", "netloc", "path", "query")

    def __init__(self, scheme: str, netloc: str, path: str, query: str) -> None:
        self.scheme = scheme
        self.netloc = netloc
        self.path = path
        self.query = query

    @property
    def query_string(self) -> str:
        return self.query

    def __str__(self) -> str:
        q = f"?{self.query}" if self.query else ""
        return f"{self.scheme}://{self.netloc}{self.path}{q}"

    def __repr__(self) -> str:
        return f"URL({str(self)!r})"


class Request:
    __slots__ = (
        "_native",
        "_headers",
        "_query_params",
        "_path_params",
        "_cookies",
        "_body",
        "_json",
        "state",
    )

    def __init__(self, native: Any) -> None:
        self._native = native
        self._headers: Headers | None = None
        self._query_params: QueryParams | None = None
        self._path_params: dict[str, str] | None = None
        self._cookies: dict[str, str] | None = None
        self._body: bytes | None = None
        self._json: Any = _UNSET
        self.state = SimpleNamespace()

    @property
    def method(self) -> str:
        return self._native.method

    @property
    def path(self) -> str:
        return self._native.path

    @property
    def headers(self) -> Headers:
        h = self._headers
        if h is None:
            h = Headers(self._native.header_items())
            self._headers = h
        return h

    @property
    def query_params(self) -> QueryParams:
        q = self._query_params
        if q is None:
            q = QueryParams(self._native.query_items())
            self._query_params = q
        return q

    @property
    def path_params(self) -> dict[str, str]:
        pp = self._path_params
        if pp is None:
            pp = self._native.path_params_dict()
            self._path_params = pp
        return pp

    @property
    def cookies(self) -> dict[str, str]:
        c = self._cookies
        if c is None:
            cookie = SimpleCookie()
            raw = self.headers.get("cookie")
            if raw:
                try:
                    cookie.load(raw)
                except Exception:
                    pass
            c = {k: m.value for k, m in cookie.items()}
            self._cookies = c
        return c

    @property
    def client(self) -> Address:
        return Address(self._native.client_host, self._native.client_port)

    @property
    def url(self) -> URL:
        host = self.headers.get("host") or "localhost"
        return URL("http", host, self.path, self._native.query_string)

    async def body(self) -> bytes:
        b = self._body
        if b is None:
            b = self._native.body
            self._body = b
        return b

    async def json(self) -> Any:
        j = self._json
        if j is _UNSET:
            j = from_json(await self.body())
            self._json = j
        return j
