"""File uploads: UploadFile and multipart/form-data parsing."""
from __future__ import annotations

import io
from typing import Any
from urllib.parse import parse_qsl, unquote


class UploadFile:
    """An uploaded file, kept in memory and exposed with async helpers."""

    def __init__(
        self,
        filename: str,
        content_type: str | None = None,
        headers: Any = None,
        data: bytes = b"",
    ) -> None:
        self.filename = filename
        self.content_type = content_type
        self.headers = headers
        self.size = len(data)
        self._file = io.BytesIO(data)

    @property
    def file(self) -> io.BytesIO:
        return self._file

    async def read(self, size: int = -1) -> bytes:
        return self._file.read(size)

    async def write(self, data: bytes) -> int:
        n = self._file.write(data)
        self.size = max(self.size, self._file.tell())
        return n

    async def seek(self, offset: int) -> int:
        return self._file.seek(offset)

    async def close(self) -> None:
        self._file.close()

    def __repr__(self) -> str:
        return f"UploadFile(filename={self.filename!r}, content_type={self.content_type!r}, size={self.size})"


class FilePart:
    """Raw file part extracted from a multipart/form-data body."""

    __slots__ = ("name", "filename", "content_type", "headers", "data")

    def __init__(
        self,
        name: str,
        filename: str,
        content_type: str | None,
        headers: list[tuple[str, str]],
        data: bytes,
    ) -> None:
        self.name = name
        self.filename = filename
        self.content_type = content_type
        self.headers = headers
        self.data = data


def _parse_header_value(value: str) -> tuple[str, dict[str, str]]:
    """Parse 'token; k=v; k2="v2"' into (token.lower(), params)."""
    pieces = value.split(";")
    token = pieces[0].strip().lower()
    params: dict[str, str] = {}
    for piece in pieces[1:]:
        if "=" not in piece:
            continue
        k, v = piece.split("=", 1)
        k = k.strip().lower()
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] == '"':
            v = v[1:-1].replace('\\"', '"').replace("\\\\", "\\")
        params[k] = v
    return token, params


def _parse_multipart(content_type: str, body: bytes) -> dict[str, list[Any]]:
    _, cparams = _parse_header_value(content_type)
    boundary = cparams.get("boundary")
    if not boundary:
        return {}
    delimiter = b"--" + boundary.encode("latin-1")
    result: dict[str, list[Any]] = {}
    for chunk in body.split(delimiter)[1:]:
        if chunk.startswith(b"--"):
            break
        if chunk.startswith(b"\r\n"):
            chunk = chunk[2:]
        elif chunk.startswith(b"\n"):
            chunk = chunk[1:]
        head_end = chunk.find(b"\r\n\r\n")
        sep_len = 4
        if head_end == -1:
            head_end = chunk.find(b"\n\n")
            sep_len = 2
            if head_end == -1:
                continue
        raw_headers = chunk[:head_end].decode("latin-1")
        data = chunk[head_end + sep_len :]
        if data.endswith(b"\r\n"):
            data = data[:-2]
        elif data.endswith(b"\n"):
            data = data[:-1]

        header_map: dict[str, str] = {}
        header_list: list[tuple[str, str]] = []
        for line in raw_headers.split("\n"):
            line = line.rstrip("\r")
            if ":" not in line:
                continue
            k, v = line.split(":", 1)
            k = k.strip().lower()
            v = v.strip()
            header_map[k] = v
            header_list.append((k, v))

        disposition = header_map.get("content-disposition")
        if not disposition:
            continue
        _, dparams = _parse_header_value(disposition)
        name = dparams.get("name")
        if not name:
            continue

        filename: str | None = None
        if "filename*" in dparams:
            raw = dparams["filename*"]
            parts = raw.split("'", 2)
            if len(parts) == 3:
                try:
                    filename = unquote(parts[2], encoding=parts[0] or "utf-8", errors="replace")
                except LookupError:
                    filename = unquote(parts[2])
            else:
                filename = unquote(raw)
        elif "filename" in dparams:
            filename = dparams["filename"]

        if filename is not None:
            value: Any = FilePart(
                name=name,
                filename=filename,
                content_type=header_map.get("content-type"),
                headers=header_list,
                data=data,
            )
        else:
            _, pparams = _parse_header_value(header_map.get("content-type", ""))
            charset = pparams.get("charset", "utf-8")
            try:
                value = data.decode(charset, "replace")
            except LookupError:
                value = data.decode("utf-8", "replace")
        result.setdefault(name, []).append(value)
    return result


def parse_form_data(content_type: str | None, body: bytes) -> dict[str, list[Any]]:
    """Parse urlencoded or multipart form data into {name: [values/FilePart]}."""
    if not content_type:
        return {}
    ctype, _ = _parse_header_value(content_type)
    if ctype == "multipart/form-data":
        return _parse_multipart(content_type, body)
    if ctype == "application/x-www-form-urlencoded":
        result: dict[str, list[Any]] = {}
        try:
            text = body.decode("utf-8", "replace")
        except Exception:
            return {}
        for k, v in parse_qsl(text, keep_blank_values=True):
            result.setdefault(k, []).append(v)
        return result
    return {}


def create_upload_file(part: FilePart) -> UploadFile:
    from .requests import Headers

    return UploadFile(
        filename=part.filename,
        content_type=part.content_type,
        headers=Headers(part.headers),
        data=part.data,
    )
