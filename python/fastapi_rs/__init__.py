"""fastapi-rs: FastAPI-compatible API with a Rust (tokio/hyper/axum) core."""
from __future__ import annotations

from pydantic import BaseModel, Field

from . import _core, status
from .applications import FastAPI
from .background import BackgroundTasks
from .exceptions import HTTPException, RequestValidationError, WebSocketException
from .params import Body, Cookie, Depends, File, Form, Header, Path, Query
from .requests import Request
from .responses import (
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from .routing import APIRouter
from .staticfiles import StaticFiles
from .uploads import UploadFile
from .cors import CORSMiddleware
from .websockets import WebSocket, WebSocketDisconnect

__version__ = _core.__version__

__all__ = [
    "FastAPI",
    "APIRouter",
    "Request",
    "WebSocket",
    "WebSocketDisconnect",
    "Response",
    "JSONResponse",
    "PlainTextResponse",
    "HTMLResponse",
    "RedirectResponse",
    "StreamingResponse",
    "HTTPException",
    "RequestValidationError",
    "WebSocketException",
    "Depends",
    "Query",
    "Path",
    "Body",
    "Header",
    "Cookie",
    "Form",
    "File",
    "UploadFile",
    "StaticFiles",
    "CORSMiddleware",
    "BackgroundTasks",
    "BaseModel",
    "Field",
    "status",
    "__version__",
]
