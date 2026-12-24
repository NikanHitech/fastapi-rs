"""HTTP status code constants (compatible with `from fastapi import status`)."""
from __future__ import annotations

from http import HTTPStatus

for _member in HTTPStatus:
    globals()[f"HTTP_{_member.value}_{_member.name}"] = _member.value

# Common aliases used by Starlette/FastAPI status module
HTTP_413_REQUEST_ENTITY_TOO_LARGE = 413
HTTP_422_UNPROCESSABLE_ENTITY = 422
HTTP_306_RESERVED = 306
HTTP_418_IM_A_TEAPOT = 418

__all__ = [name for name in globals() if name.startswith("HTTP_")]
