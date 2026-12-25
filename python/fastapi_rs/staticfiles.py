"""Static file serving for ``app.mount("/static", StaticFiles(...))``."""
from __future__ import annotations

import asyncio
import mimetypes
import os
from pathlib import Path

from .responses import PlainTextResponse, Response


class StaticFiles:
    """Serve files from a directory. Path traversal outside it is rejected."""

    def __init__(
        self,
        *,
        directory: str | os.PathLike[str],
        html: bool = False,
        check_dir: bool = True,
    ) -> None:
        self.directory = Path(directory)
        if check_dir and not self.directory.is_dir():
            raise RuntimeError(f"StaticFiles directory '{self.directory}' does not exist")
        self.html = html
        self._root = self.directory.resolve()

    async def get_response(self, path: str) -> Response:
        rel = path.lstrip("/")
        target = (self._root / rel).resolve()
        try:
            target.relative_to(self._root)
        except ValueError:
            return PlainTextResponse("Not Found", status_code=404)
        if target.is_dir():
            if self.html and (target / "index.html").is_file():
                target = target / "index.html"
            else:
                return PlainTextResponse("Not Found", status_code=404)
        if not target.is_file():
            return PlainTextResponse("Not Found", status_code=404)
        if target.suffix == ".html" and self.html:
            ctype = "text/html"
        else:
            ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in (
            "application/javascript",
            "application/json",
            "image/svg+xml",
        ):
            ctype += "; charset=utf-8"
        data = await asyncio.to_thread(target.read_bytes)
        return Response(data, media_type=ctype)

    async def __call__(self, path: str) -> Response:
        return await self.get_response(path)
