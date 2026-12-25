"""Compilation of FastAPI-style endpoints/dependencies into per-route plans.

Everything that can be computed once (signatures, Pydantic adapters, aliases,
dependency graph) is computed at startup so the per-request hot path is as
small as possible.
"""
from __future__ import annotations

import asyncio
import dataclasses
import functools
import inspect
import re
import traceback
import types
import typing
from typing import Annotated, Any, Literal, Union, get_args, get_origin, get_type_hints

from pydantic import BaseModel, Field, TypeAdapter, ValidationError
from pydantic.fields import FieldInfo
from pydantic_core import PydanticUndefined, from_json, to_json

import sys

from .background import BackgroundTasks
from .exceptions import HTTPException, RequestValidationError
from .params import (
    BodySpec,
    CookieSpec,
    DependsSpec,
    FileSpec,
    FormSpec,
    HeaderSpec,
    PathSpec,
    QuerySpec,
    _Spec,
)
from .requests import Request
from .responses import _JSON_HEADERS, Response, StreamingResponse, _json_fallback, dumps_json
from .uploads import FilePart, UploadFile, create_upload_file, parse_form_data
from .websockets import WebSocket, WebSocketDisconnect

_MISSING = object()
_EMPTY = inspect.Parameter.empty


def eprintln(*args: Any) -> None:
    print(*args, file=sys.stderr, flush=True)
_PATH_PARAM_RE = re.compile(r"\{([^}:]+)(?::[^}]+)?\}")
_UNION_TYPES = (Union, types.UnionType)


def parse_placeholders(path: str) -> set[str]:
    return set(_PATH_PARAM_RE.findall(path))


# ---------------------------------------------------------------------------
# Type helpers
# ---------------------------------------------------------------------------


def _is_scalar_ann(ann: Any) -> bool:
    if ann is _EMPTY or ann is Any:
        return True
    origin = get_origin(ann)
    if origin in _UNION_TYPES:
        args = [a for a in get_args(ann) if a is not type(None)]
        return bool(args) and all(_is_scalar_ann(a) for a in args)
    if origin is Literal:
        return True
    if origin is not None:
        return False
    if isinstance(ann, type):
        if issubclass(ann, BaseModel):
            return False
        return True
    return False


def _looks_like_body(ann: Any) -> bool:
    if ann is _EMPTY or ann is Any:
        return False
    origin = get_origin(ann)
    if origin in _UNION_TYPES:
        args = [a for a in get_args(ann) if a is not type(None)]
        return bool(args) and all(_looks_like_body(a) for a in args)
    if origin in (list, set, frozenset, tuple, typing.Sequence):
        args = get_args(ann)
        if not args:
            return False
        return not all(_is_scalar_ann(a) for a in args)
    if isinstance(ann, type):
        if issubclass(ann, BaseModel):
            return True
        if issubclass(ann, dict):
            return True
        if dataclasses.is_dataclass(ann):
            return True
    if hasattr(typing, "is_typeddict") and typing.is_typeddict(ann):
        return True
    return False


def _is_sequence_ann(ann: Any) -> bool:
    origin = get_origin(ann)
    if origin in _UNION_TYPES:
        return any(_is_sequence_ann(a) for a in get_args(ann) if a is not type(None))
    if origin in (list, set, frozenset, tuple, typing.Sequence):
        return True
    return False


def _call_kind(func: Any) -> str:
    target = func
    if not (inspect.isfunction(target) or inspect.ismethod(target)):
        target = getattr(target, "__call__", target)
    if inspect.isasyncgenfunction(target):
        return "asyncgen"
    if inspect.isgeneratorfunction(target):
        return "syncgen"
    if inspect.iscoroutinefunction(target):
        return "async"
    return "sync"


def _resolve_hints(func: Any) -> dict[str, Any]:
    target = func
    if not (inspect.isfunction(target) or inspect.ismethod(target)):
        target = getattr(target, "__call__", target)
    try:
        return get_type_hints(target, include_extras=True)
    except Exception:
        return dict(getattr(target, "__annotations__", {}) or {})


# ---------------------------------------------------------------------------
# Parameter plans
# ---------------------------------------------------------------------------


class ValueParam:
    __slots__ = (
        "name",
        "lookup",
        "schema_name",
        "adapter",
        "required",
        "default",
        "is_list",
        "kind",
        "file_mode",
    )

    def __init__(
        self,
        name: str,
        lookup: str,
        schema_name: str,
        adapter: Any,
        required: bool,
        default: Any,
        is_list: bool,
        kind: str,
        file_mode: str = "",
    ) -> None:
        self.name = name
        self.lookup = lookup
        self.schema_name = schema_name
        self.adapter = adapter
        self.required = required
        self.default = default
        self.is_list = is_list
        self.kind = kind
        self.file_mode = file_mode


class CompiledCallable:
    __slots__ = (
        "func",
        "name",
        "kind",
        "path_params",
        "query_params",
        "header_params",
        "cookie_params",
        "form_params",
        "file_params",
        "body_params",
        "body_embed",
        "dep_params",
        "req_param",
        "ws_param",
        "bg_param",
    )

    def __init__(self, func: Any) -> None:
        self.func = func
        self.name = getattr(func, "__name__", type(func).__name__)
        self.kind = _call_kind(func)
        self.path_params: list[ValueParam] = []
        self.query_params: list[ValueParam] = []
        self.header_params: list[ValueParam] = []
        self.cookie_params: list[ValueParam] = []
        self.form_params: list[ValueParam] = []
        self.file_params: list[ValueParam] = []
        self.body_params: list[ValueParam] = []
        self.body_embed = False
        self.dep_params: list[tuple[str | None, DependsSpec, "CompiledCallable"]] = []
        self.req_param: str | None = None
        self.ws_param: str | None = None
        self.bg_param: str | None = None

    # -- extraction ---------------------------------------------------------
    def extract_params(self, ctx: "_RequestContext", kwargs: dict[str, Any], errors: list[dict[str, Any]]) -> None:
        if self.path_params:
            pp = ctx.path_params()
            for p in self.path_params:
                raw = pp.get(p.lookup)
                if raw is None:
                    errors.append(
                        {"type": "missing", "loc": ("path", p.lookup), "msg": "Field required", "input": None}
                    )
                    continue
                _validate(p, raw, kwargs, errors, ("path", p.lookup))
        if self.query_params:
            qm = ctx.query_map()
            for p in self.query_params:
                vals = qm.get(p.lookup)
                if vals is None:
                    if p.required:
                        errors.append(
                            {"type": "missing", "loc": ("query", p.lookup), "msg": "Field required", "input": None}
                        )
                    else:
                        kwargs[p.name] = p.default
                    continue
                raw = vals if p.is_list else vals[-1]
                _validate(p, raw, kwargs, errors, ("query", p.lookup))
        if self.header_params:
            hm = ctx.header_map()
            for p in self.header_params:
                raw = hm.get(p.lookup)
                if raw is None:
                    if p.required:
                        errors.append(
                            {"type": "missing", "loc": ("header", p.lookup), "msg": "Field required", "input": None}
                        )
                    else:
                        kwargs[p.name] = p.default
                    continue
                _validate(p, raw, kwargs, errors, ("header", p.lookup))
        if self.cookie_params:
            cookies = ctx.cookie_map()
            for p in self.cookie_params:
                raw = cookies.get(p.lookup)
                if raw is None:
                    if p.required:
                        errors.append(
                            {"type": "missing", "loc": ("cookie", p.lookup), "msg": "Field required", "input": None}
                        )
                    else:
                        kwargs[p.name] = p.default
                    continue
                _validate(p, raw, kwargs, errors, ("cookie", p.lookup))
        if self.form_params or self.file_params:
            self._extract_form(ctx, kwargs, errors)
        if self.body_params:
            self._extract_body(ctx, kwargs, errors)

    def _extract_form(self, ctx: "_RequestContext", kwargs: dict[str, Any], errors: list[dict[str, Any]]) -> None:
        fm = ctx.form_map()
        for p in self.form_params:
            vals = [v for v in fm.get(p.lookup, ()) if not isinstance(v, FilePart)]
            if not vals:
                if p.required:
                    errors.append(
                        {"type": "missing", "loc": ("body", p.lookup), "msg": "Field required", "input": None}
                    )
                else:
                    kwargs[p.name] = p.default
                continue
            raw = vals if p.is_list else vals[-1]
            _validate(p, raw, kwargs, errors, ("body", p.lookup))

        for p in self.file_params:
            vals = [v for v in fm.get(p.lookup, ()) if isinstance(v, FilePart)]
            if not vals:
                if p.required:
                    errors.append(
                        {"type": "missing", "loc": ("body", p.lookup), "msg": "Field required", "input": None}
                    )
                else:
                    kwargs[p.name] = p.default
                continue

            def convert(part: FilePart) -> Any:
                if p.file_mode == "upload":
                    return ctx.make_upload(part)
                if p.file_mode == "bytes":
                    return part.data
                return part.data.decode("utf-8", "replace")

            if p.is_list:
                raw: Any = [convert(v) for v in vals]
            else:
                raw = convert(vals[-1])
            if p.adapter is None:
                kwargs[p.name] = raw
            else:
                _validate(p, raw, kwargs, errors, ("body", p.lookup))

    def _extract_body(self, ctx: "_RequestContext", kwargs: dict[str, Any], errors: list[dict[str, Any]]) -> None:
        raw_bytes = ctx.body_bytes()
        if not self.body_embed:
            p = self.body_params[0]
            if not raw_bytes:
                if p.required:
                    errors.append({"type": "missing", "loc": ("body",), "msg": "Field required", "input": None})
                else:
                    kwargs[p.name] = p.default
                return
            parsed, err = ctx.json_parsed()
            if err is not None:
                errors.append(_json_invalid_error(err))
                return
            _validate(p, parsed, kwargs, errors, ("body",))
            return

        if not raw_bytes:
            errors.append({"type": "missing", "loc": ("body",), "msg": "Field required", "input": None})
            return
        parsed, err = ctx.json_parsed()
        if err is not None:
            errors.append(_json_invalid_error(err))
            return
        if not isinstance(parsed, dict):
            errors.append(
                {
                    "type": "dict_type",
                    "loc": ("body",),
                    "msg": "Input should be a valid dictionary",
                    "input": parsed,
                }
            )
            return
        for p in self.body_params:
            if p.lookup in parsed:
                _validate(p, parsed[p.lookup], kwargs, errors, ("body", p.lookup))
            elif p.required:
                errors.append(
                    {"type": "missing", "loc": ("body", p.lookup), "msg": "Field required", "input": parsed}
                )
            else:
                kwargs[p.name] = p.default


def _validate(
    p: ValueParam,
    raw: Any,
    kwargs: dict[str, Any],
    errors: list[dict[str, Any]],
    prefix: tuple[Any, ...],
) -> None:
    try:
        kwargs[p.name] = p.adapter.validate_python(raw)
    except ValidationError as exc:
        for e in exc.errors():
            ne = dict(e)
            ne["loc"] = prefix + tuple(e.get("loc", ()))
            errors.append(ne)


def _json_invalid_error(exc: Exception) -> dict[str, Any]:
    if isinstance(exc, ValidationError):
        errs = exc.errors()
        if errs:
            e = dict(errs[0])
            loc = tuple(e.get("loc", ()))
            e["loc"] = ("body",) + loc if loc else ("body",)
            e.setdefault("input", {})
            return e
    return {
        "type": "json_invalid",
        "loc": ("body",),
        "msg": "JSON decode error",
        "input": {},
        "ctx": {"error": str(exc)},
    }


# ---------------------------------------------------------------------------
# Runtime context
# ---------------------------------------------------------------------------


class _RequestContext:
    __slots__ = (
        "native",
        "executor",
        "request",
        "_path",
        "_query",
        "_headers",
        "_body",
        "_json",
        "_form",
        "uploads",
        "background_tasks",
        "dep_cache",
        "cleanups",
        "websocket",
    )

    def __init__(self, native: Any, executor: Any) -> None:
        self.native = native
        self.executor = executor
        self.request: Request | None = None
        self.websocket: WebSocket | None = None
        self._path: Any = _MISSING
        self._query: Any = _MISSING
        self._headers: Any = _MISSING
        self._body: Any = _MISSING
        self._json: Any = _MISSING
        self._form: Any = _MISSING
        self.uploads: list[UploadFile] = []
        self.background_tasks: BackgroundTasks | None = None
        self.dep_cache: dict[Any, Any] = {}
        self.cleanups: list[tuple[str, Any]] = []

    def get_request(self) -> Request:
        req = self.request
        if req is None:
            req = Request(self.native)
            self.request = req
        return req

    def get_background_tasks(self) -> BackgroundTasks:
        bt = self.background_tasks
        if bt is None:
            bt = BackgroundTasks()
            self.background_tasks = bt
        return bt

    def get_websocket(self) -> WebSocket:
        ws = self.websocket
        if ws is None:
            raise RuntimeError("WebSocket can only be injected into websocket endpoints/dependencies")
        return ws

    def path_params(self) -> dict[str, str]:
        pp = self._path
        if pp is _MISSING:
            pp = self.native.path_params_dict()
            self._path = pp
        return pp

    def query_map(self) -> dict[str, list[str]]:
        qm = self._query
        if qm is _MISSING:
            qm = {}
            for k, v in self.native.query_items():
                lst = qm.get(k)
                if lst is None:
                    qm[k] = [v]
                else:
                    lst.append(v)
            self._query = qm
        return qm

    def header_map(self) -> dict[str, str]:
        hm = self._headers
        if hm is _MISSING:
            hm = {}
            for k, v in self.native.header_items():
                hm[k] = v
            self._headers = hm
        return hm

    def body_bytes(self) -> bytes:
        b = self._body
        if b is _MISSING:
            b = self.native.body
            self._body = b
        return b

    def json_parsed(self) -> tuple[Any, Exception | None]:
        j = self._json
        if j is _MISSING:
            raw = self.body_bytes()
            try:
                j = (from_json(raw), None)
            except Exception as exc:
                j = (None, exc)
            self._json = j
        return j

    def cookie_map(self) -> dict[str, str]:
        return self.get_request().cookies

    def form_map(self) -> dict[str, list[Any]]:
        fm = self._form
        if fm is _MISSING:
            content_type = self.get_request().headers.get("content-type")
            try:
                fm = parse_form_data(content_type, self.body_bytes())
            except Exception:
                traceback.print_exc()
                fm = {}
            self._form = fm
        return fm

    def make_upload(self, part: FilePart) -> UploadFile:
        uf = create_upload_file(part)
        self.uploads.append(uf)
        return uf

    async def close(self) -> None:
        cleanups = self.cleanups
        while cleanups:
            kind, gen = cleanups.pop()
            try:
                if kind == "agen":
                    try:
                        await gen.__anext__()
                    except StopAsyncIteration:
                        pass
                    else:
                        await gen.aclose()
                else:
                    loop = asyncio.get_running_loop()
                    try:
                        await loop.run_in_executor(self.executor, gen.__next__)
                    except StopIteration:
                        pass
                    else:
                        gen.close()
            except Exception:
                traceback.print_exc()
        for uf in self.uploads:
            try:
                await uf.close()
            except Exception:
                pass
        self.uploads.clear()

    async def finalize(self) -> None:
        bt = self.background_tasks
        if bt is not None and bt.tasks:
            await bt.run(self.executor)
        await self.close()

    def spawn_finalize(self) -> None:
        task = asyncio.get_running_loop().create_task(self.finalize())
        _finalizer_tasks.add(task)
        task.add_done_callback(_finalizer_tasks.discard)


_finalizer_tasks: set[asyncio.Task[Any]] = set()


def _find_exception_handler(handlers: dict[Any, Any] | None, exc: Exception) -> Any:
    if not handlers:
        return None
    for cls in type(exc).__mro__:
        handler = handlers.get(cls)
        if handler is not None:
            return handler
    if isinstance(exc, HTTPException):
        handler = handlers.get(exc.status_code)
        if handler is not None:
            return handler
    return None


# ---------------------------------------------------------------------------
# Compilation
# ---------------------------------------------------------------------------


def _is_request_class(ann: Any) -> bool:
    return isinstance(ann, type) and issubclass(ann, Request)


def _is_background_tasks_class(ann: Any) -> bool:
    return isinstance(ann, type) and issubclass(ann, BackgroundTasks)


def _unwrap_optional(ann: Any) -> Any:
    if get_origin(ann) in _UNION_TYPES:
        args = [a for a in get_args(ann) if a is not type(None)]
        if len(args) == 1:
            return args[0]
    return ann


def _file_mode(annotation: Any) -> str:
    base = _unwrap_optional(annotation)
    origin = get_origin(base)
    if origin in (list, set, frozenset, tuple, typing.Sequence):
        args = get_args(base)
        inner = _unwrap_optional(args[0]) if args else UploadFile
        if inner is bytes:
            return "bytes"
        if inner is str:
            return "str"
        return "upload"
    if base is bytes:
        return "bytes"
    if base is str:
        return "str"
    return "upload"


def compile_callable(
    func: Any,
    scope: dict[Any, CompiledCallable],
    path_placeholders: set[str],
    extra_dependencies: tuple[Any, ...] | list[Any] = (),
    websocket: bool = False,
) -> CompiledCallable:
    if not extra_dependencies:
        cached = scope.get(func)
        if cached is not None:
            return cached

    cf = CompiledCallable(func)
    sig = inspect.signature(func)
    hints = _resolve_hints(func)

    for pname, param in sig.parameters.items():
        if param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
            continue

        raw_default = param.default
        annotation = hints.get(pname, param.annotation)
        spec: Any = None
        field_info_user: FieldInfo | None = None

        if get_origin(annotation) is Annotated:
            args = get_args(annotation)
            base = args[0]
            remaining: list[Any] = []
            for meta in args[1:]:
                if isinstance(meta, (_Spec, DependsSpec)):
                    spec = meta
                elif isinstance(meta, FieldInfo):
                    field_info_user = meta
                else:
                    remaining.append(meta)
            annotation = Annotated[base, *remaining] if remaining else base

        if isinstance(raw_default, (DependsSpec, _Spec)):
            spec = raw_default
            assigned_default: Any = _EMPTY
        else:
            assigned_default = raw_default

        if isinstance(spec, DependsSpec):
            dep_func = spec.dependency
            if dep_func is None:
                raise TypeError(f"Depends() requires a dependency for parameter '{pname}' of {cf.name}")
            sub = compile_callable(dep_func, scope, path_placeholders)
            cf.dep_params.append((pname, spec, sub))
            continue

        if _is_request_class(annotation):
            cf.req_param = pname
            continue

        if isinstance(annotation, type) and issubclass(annotation, WebSocket):
            cf.ws_param = pname
            continue

        if _is_background_tasks_class(annotation):
            if websocket:
                raise TypeError(
                    f"WebSocket endpoint '{cf.name}' cannot use BackgroundTasks"
                )
            cf.bg_param = pname
            continue

        if assigned_default is not _EMPTY:
            default_val = assigned_default
        elif isinstance(spec, _Spec):
            default_val = spec.default
        else:
            default_val = PydanticUndefined
        required = default_val is Ellipsis or default_val is PydanticUndefined
        default = None if required else default_val

        if isinstance(spec, PathSpec):
            kind = "path"
        elif isinstance(spec, QuerySpec):
            kind = "query"
        elif isinstance(spec, HeaderSpec):
            kind = "header"
        elif isinstance(spec, BodySpec):
            kind = "body"
        elif isinstance(spec, CookieSpec):
            kind = "cookie"
        elif isinstance(spec, FileSpec):
            kind = "file"
        elif isinstance(spec, FormSpec):
            kind = "form"
        elif spec is None:
            if pname in path_placeholders:
                kind = "path"
            elif _looks_like_body(annotation):
                kind = "body"
            else:
                kind = "query"
        else:
            kind = "query"

        if kind in ("body", "form", "file") and websocket:
            raise TypeError(
                f"WebSocket endpoint '{cf.name}' cannot have body/form parameter '{pname}'"
            )

        # body params are always required unless a default/None was provided
        if kind == "path":
            required = True
            default = None

        if annotation is _EMPTY:
            annotation = Any

        # Build Pydantic adapter (validation core is Rust via pydantic-core)
        metadata: list[Any] = []
        if field_info_user is not None:
            metadata.append(field_info_user)
        if isinstance(spec, _Spec) and spec.field_kwargs:
            metadata.append(Field(**spec.field_kwargs))
        file_mode = ""
        if kind == "file":
            file_mode = _file_mode(annotation)
        if kind == "file" and file_mode == "upload":
            adapter = None
        else:
            ann = Annotated[annotation, *metadata] if metadata else annotation
            adapter = TypeAdapter(ann)

        # Names
        if isinstance(spec, _Spec) and spec.alias:
            schema_name = spec.alias
        elif kind == "header":
            if isinstance(spec, HeaderSpec) and not spec.convert_underscores:
                schema_name = pname
            else:
                schema_name = pname.replace("_", "-")
        else:
            schema_name = pname

        if kind == "path":
            lookup = schema_name if schema_name in path_placeholders else pname
        elif kind == "header":
            lookup = schema_name.lower()
        else:
            lookup = schema_name

        vp = ValueParam(
            name=pname,
            lookup=lookup,
            schema_name=schema_name,
            adapter=adapter,
            required=required,
            default=default,
            is_list=_is_sequence_ann(annotation),
            kind=kind,
            file_mode=file_mode,
        )
        if kind == "path":
            cf.path_params.append(vp)
        elif kind == "query":
            cf.query_params.append(vp)
        elif kind == "header":
            cf.header_params.append(vp)
        elif kind == "cookie":
            cf.cookie_params.append(vp)
        elif kind == "form":
            cf.form_params.append(vp)
        elif kind == "file":
            cf.file_params.append(vp)
        else:
            cf.body_params.append(vp)

    if cf.body_params and (cf.form_params or cf.file_params):
        raise TypeError(f"endpoint '{cf.name}' cannot mix JSON body and Form/File parameters")

    if cf.body_params:
        if len(cf.body_params) > 1:
            cf.body_embed = True
        else:
            spec = None
            # detect Body(embed=True) was handled via spec only if marker existed
            cf.body_embed = _body_embed_requested(func, cf.body_params[0].name, hints, sig)

    for dep in extra_dependencies:
        dep_spec = dep if isinstance(dep, DependsSpec) else DependsSpec(dep)
        if dep_spec.dependency is None:
            raise TypeError(f"invalid dependency in dependencies= for {cf.name}")
        sub = compile_callable(dep_spec.dependency, scope, path_placeholders)
        cf.dep_params.append((None, dep_spec, sub))

    if not extra_dependencies:
        scope[func] = cf
    return cf


def _body_embed_requested(func: Any, pname: str, hints: dict[str, Any], sig: inspect.Signature) -> bool:
    param = sig.parameters.get(pname)
    if param is not None:
        raw = param.default
        if isinstance(raw, BodySpec):
            return bool(raw.embed)
        annotation = hints.get(pname, param.annotation)
        if get_origin(annotation) is Annotated:
            for meta in get_args(annotation)[1:]:
                if isinstance(meta, BodySpec):
                    return bool(meta.embed)
    return False


# ---------------------------------------------------------------------------
# Invocation
# ---------------------------------------------------------------------------


async def resolve_callable(cf: CompiledCallable, ctx: _RequestContext, errors: list[dict[str, Any]]) -> Any:
    kwargs: dict[str, Any] = {}
    failed = False
    for pname, spec, sub in cf.dep_params:
        if pname is not None and spec.use_cache:
            cached = ctx.dep_cache.get(sub.func, _MISSING)
            if cached is not _MISSING:
                kwargs[pname] = cached
                continue
        before = len(errors)
        val = await resolve_callable(sub, ctx, errors)
        if len(errors) > before:
            failed = True
        elif pname is not None and spec.use_cache:
            ctx.dep_cache[sub.func] = val
        if pname is not None:
            kwargs[pname] = val

    before = len(errors)
    cf.extract_params(ctx, kwargs, errors)
    if failed or len(errors) > before:
        return None
    if cf.req_param is not None:
        kwargs[cf.req_param] = ctx.get_request()
    if cf.ws_param is not None:
        kwargs[cf.ws_param] = ctx.get_websocket()
    if cf.bg_param is not None:
        kwargs[cf.bg_param] = ctx.get_background_tasks()
    return await _invoke_func(cf, ctx, kwargs)


def _close_sync_gen(gen: Any) -> None:
    try:
        next(gen)
    except StopIteration:
        pass
    else:
        gen.close()


async def _invoke_func(cf: CompiledCallable, ctx: _RequestContext, kwargs: dict[str, Any]) -> Any:
    kind = cf.kind
    if kind == "async":
        return await cf.func(**kwargs)
    if kind == "asyncgen":
        agen = cf.func(**kwargs)
        try:
            val = await agen.__anext__()
        except StopAsyncIteration:
            raise RuntimeError(f"dependency generator '{cf.name}' did not yield") from None
        ctx.cleanups.append(("agen", agen))
        return val
    if kind == "syncgen":
        gen = cf.func(**kwargs)
        loop = asyncio.get_running_loop()
        try:
            val = await loop.run_in_executor(ctx.executor, gen.__next__)
        except StopIteration:
            raise RuntimeError(f"dependency generator '{cf.name}' did not yield") from None
        ctx.cleanups.append(("sgen", gen))
        return val
    # plain sync callable -> run in thread pool so the event loop is not blocked
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(ctx.executor, functools.partial(cf.func, **kwargs))


# ---------------------------------------------------------------------------
# Compiled route
# ---------------------------------------------------------------------------


class CompiledRoute:
    __slots__ = (
        "route_id",
        "method",
        "path",
        "status_code",
        "response_adapter",
        "func",
        "endpoint",
        "name",
        "summary",
        "description",
        "tags",
        "include_in_schema",
        "parameters_meta",
        "body_meta",
        "response_schema",
        "responses",
        "response_description",
    )

    def __init__(
        self,
        route_id: int,
        method: str,
        path: str,
        status_code: int,
        response_adapter: TypeAdapter | None,
        func: CompiledCallable,
        endpoint: Any,
        name: str,
        summary: str | None,
        description: str | None,
        tags: list[str],
        include_in_schema: bool,
        parameters_meta: list[dict[str, Any]],
        body_meta: dict[str, Any] | None,
        response_schema: dict[str, Any] | None,
        responses: dict[Any, Any] | None = None,
        response_description: str = "Successful Response",
    ) -> None:
        self.route_id = route_id
        self.method = method
        self.path = path
        self.status_code = status_code
        self.response_adapter = response_adapter
        self.func = func
        self.endpoint = endpoint
        self.name = name
        self.summary = summary
        self.description = description
        self.tags = tags
        self.include_in_schema = include_in_schema
        self.parameters_meta = parameters_meta
        self.body_meta = body_meta
        self.response_schema = response_schema
        self.responses = responses
        self.response_description = response_description

    async def invoke(
        self,
        native: Any,
        executor: Any,
        exception_handlers: dict[Any, Any] | None = None,
    ) -> tuple[int, list[tuple[bytes, bytes]], Any]:
        ctx = _RequestContext(native, executor)
        errors: list[dict[str, Any]] = []
        deferred_cleanup = False
        success = False
        try:
            result = await resolve_callable(self.func, ctx, errors)
            if errors:
                raise RequestValidationError(errors)
            if isinstance(result, Response):
                if isinstance(result, StreamingResponse):
                    result._defer_cleanup(ctx.finalize)
                    raw = result.raw()
                    deferred_cleanup = True
                    success = True
                    return raw
                success = True
                return result.raw()
            if self.response_adapter is not None:
                body = self.response_adapter.dump_json(result)
            else:
                body = dumps_json(result)
            success = True
            return (self.status_code, _JSON_HEADERS, body)
        except Exception as exc:
            raw = await self._handle_exception(ctx, exc, exception_handlers)
            if raw is not None:
                return raw
            raise
        finally:
            if not deferred_cleanup:
                if success and ctx.background_tasks is not None and ctx.background_tasks.tasks:
                    ctx.spawn_finalize()
                else:
                    await ctx.close()

    async def _handle_exception(
        self,
        ctx: _RequestContext,
        exc: Exception,
        exception_handlers: dict[Any, Any] | None,
    ) -> tuple[int, list[tuple[bytes, bytes]], Any] | None:
        handler = _find_exception_handler(exception_handlers, exc)
        if handler is not None:
            result = handler(ctx.get_request(), exc)
            if inspect.isawaitable(result):
                result = await result
            if not isinstance(result, Response):
                raise TypeError(
                    f"exception handler must return a Response, got {type(result).__name__}"
                )
            return result.raw()
        if isinstance(exc, RequestValidationError):
            body = to_json({"detail": exc.errors()}, fallback=_json_fallback)
            return (422, _JSON_HEADERS, body)
        if isinstance(exc, HTTPException):
            headers = _JSON_HEADERS
            if exc.headers:
                hs: list[tuple[bytes, bytes]] = [(b"content-type", b"application/json")]
                for k, v in exc.headers.items():
                    hs.append((str(k).lower().encode("latin-1"), str(v).encode("latin-1")))
                headers = hs
            body = to_json({"detail": exc.detail}, fallback=_json_fallback)
            return (exc.status_code, headers, body)
        return None


class CompiledWsRoute:
    __slots__ = ("route_id", "path", "func", "endpoint", "name")

    def __init__(self, route_id: int, path: str, func: CompiledCallable, endpoint: Any, name: str) -> None:
        self.route_id = route_id
        self.path = path
        self.func = func
        self.endpoint = endpoint
        self.name = name

    async def invoke(self, native_req: Any, native_ws: Any, executor: Any) -> None:
        ctx = _RequestContext(native_req, executor)
        ws = WebSocket(native_req, native_ws)
        ctx.websocket = ws
        errors: list[dict[str, Any]] = []
        try:
            await resolve_callable(self.func, ctx, errors)
            if errors:
                eprintln(f"[fastapi-rs] websocket validation error on {self.path}: {errors}")
                try:
                    await ws.close(code=1008, reason="Validation error")
                except Exception:
                    pass
        except WebSocketDisconnect:
            pass
        except HTTPException as exc:
            try:
                await ws.close(code=1000, reason=str(exc.detail)[:120])
            except Exception:
                pass
        except Exception:
            traceback.print_exc()
            try:
                await ws.close(code=1011, reason="Internal Server Error")
            except Exception:
                pass
        finally:
            await ctx.close()


# ---------------------------------------------------------------------------
# OpenAPI metadata helpers
# ---------------------------------------------------------------------------


def _collect_param_groups(cf: CompiledCallable, seen: set[int]) -> list[tuple[list[ValueParam], str]]:
    if id(cf) in seen:
        return []
    seen.add(id(cf))
    groups: list[tuple[list[ValueParam], str]] = [
        (cf.path_params, "path"),
        (cf.query_params, "query"),
        (cf.header_params, "header"),
        (cf.cookie_params, "cookie"),
    ]
    for _pname, _spec, sub in cf.dep_params:
        groups.extend(_collect_param_groups(sub, seen))
    return groups


def parameter_metas(cf: CompiledCallable) -> list[dict[str, Any]]:
    metas: list[dict[str, Any]] = []
    seen_names: set[tuple[str, str]] = set()
    for group, kind in _collect_param_groups(cf, set()):
        for p in group:
            key = (kind, p.schema_name)
            if key in seen_names:
                continue
            seen_names.add(key)
            schema = p.adapter.json_schema()
            if not p.required and p.default is not None and isinstance(p.default, (str, int, float, bool)):
                schema = {**schema, "default": p.default}
            metas.append(
                {
                    "name": p.schema_name,
                    "in": kind,
                    "required": True if kind == "path" else p.required,
                    "schema": schema,
                }
            )
    return metas


def body_meta(cf: CompiledCallable) -> dict[str, Any] | None:
    if cf.form_params or cf.file_params:
        props: dict[str, Any] = {}
        req_keys: list[str] = []
        for p in cf.form_params:
            schema = p.adapter.json_schema() if p.adapter is not None else {"type": "string"}
            if not p.required and p.default is not None and isinstance(p.default, (str, int, float, bool)):
                schema = {**schema, "default": p.default}
            props[p.lookup] = schema
            if p.required:
                req_keys.append(p.lookup)
        for p in cf.file_params:
            item_schema: dict[str, Any] = {"type": "string", "format": "binary"}
            if p.adapter is not None:
                schema = p.adapter.json_schema()
                if isinstance(schema, dict):
                    if schema.get("type") == "string":
                        item_schema = {**schema, "format": "binary"}
                    else:
                        item_schema = schema
            props[p.lookup] = (
                {"type": "array", "items": item_schema} if p.is_list else item_schema
            )
            if p.required:
                req_keys.append(p.lookup)
        schema = {"type": "object", "properties": props}
        if req_keys:
            schema["required"] = req_keys
        content_type = (
            "multipart/form-data"
            if cf.file_params
            else "application/x-www-form-urlencoded"
        )
        return {
            "schema": schema,
            "required": any(p.required for p in cf.form_params)
            or any(p.required for p in cf.file_params),
            "content_type": content_type,
        }
    if not cf.body_params:
        return None
    if cf.body_embed:
        props: dict[str, Any] = {}
        req_keys: list[str] = []
        for p in cf.body_params:
            props[p.lookup] = p.adapter.json_schema()
            if p.required:
                req_keys.append(p.lookup)
        schema: dict[str, Any] = {"type": "object", "properties": props}
        if req_keys:
            schema["required"] = req_keys
        return {"schema": schema, "required": any(p.required for p in cf.body_params)}
    p = cf.body_params[0]
    return {"schema": p.adapter.json_schema(), "required": p.required}
