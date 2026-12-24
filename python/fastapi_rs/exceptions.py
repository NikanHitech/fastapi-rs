"""Exception types mirroring FastAPI."""
from __future__ import annotations

from http import HTTPStatus
from typing import Any


class HTTPException(Exception):
    def __init__(self, status_code: int, detail: Any = None, headers: dict[str, str] | None = None) -> None:
        if detail is None:
            try:
                detail = HTTPStatus(status_code).phrase
            except ValueError:
                detail = ""
        self.status_code = int(status_code)
        self.detail = detail
        self.headers = headers
        super().__init__(detail)


class RequestValidationError(Exception):
    def __init__(self, errors: list[dict[str, Any]]) -> None:
        self._errors = errors
        super().__init__(str(errors))

    def errors(self) -> list[dict[str, Any]]:
        return self._errors


class WebSocketException(Exception):
    def __init__(self, code: int, reason: str | None = None) -> None:
        self.code = code
        self.reason = reason
        super().__init__(reason)
