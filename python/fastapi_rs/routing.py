"""APIRouter and route definitions (FastAPI-compatible surface)."""
from __future__ import annotations

from typing import Any, Callable

from .params import DependsSpec


def _wrap_dep(dep: Any) -> DependsSpec:
    return dep if isinstance(dep, DependsSpec) else DependsSpec(dep)


class RouteDef:
    __slots__ = (
        "path",
        "methods",
        "endpoint",
        "status_code",
        "response_model",
        "tags",
        "summary",
        "description",
        "name",
        "dependencies",
        "include_in_schema",
        "responses",
        "response_description",
    )

    def __init__(
        self,
        path: str,
        methods: list[str],
        endpoint: Callable[..., Any],
        status_code: int,
        response_model: Any,
        tags: list[str],
        summary: str | None,
        description: str | None,
        name: str,
        dependencies: list[DependsSpec],
        include_in_schema: bool,
        responses: dict[Any, Any] | None = None,
        response_description: str = "Successful Response",
    ) -> None:
        self.path = path
        self.methods = methods
        self.endpoint = endpoint
        self.status_code = status_code
        self.response_model = response_model
        self.tags = tags
        self.summary = summary
        self.description = description
        self.name = name
        self.dependencies = dependencies
        self.include_in_schema = include_in_schema
        self.responses = responses
        self.response_description = response_description


class WebSocketRouteDef:
    __slots__ = ("path", "endpoint", "name", "dependencies")

    def __init__(
        self,
        path: str,
        endpoint: Callable[..., Any],
        name: str,
        dependencies: list[DependsSpec],
    ) -> None:
        self.path = path
        self.endpoint = endpoint
        self.name = name
        self.dependencies = dependencies


class APIRouter:
    def __init__(
        self,
        *,
        prefix: str = "",
        tags: list[str] | None = None,
        dependencies: list[Any] | None = None,
        **kwargs: Any,
    ) -> None:
        self.prefix = prefix or ""
        self.tags = list(tags or [])
        self.dependencies = [_wrap_dep(d) for d in (dependencies or [])]
        self.routes: list[RouteDef] = []
        self.ws_routes: list[WebSocketRouteDef] = []

    def add_api_route(
        self,
        path: str,
        endpoint: Callable[..., Any],
        *,
        methods: list[str] | str | None = None,
        status_code: int = 200,
        response_model: Any = None,
        tags: list[str] | None = None,
        summary: str | None = None,
        description: str | None = None,
        name: str | None = None,
        dependencies: list[Any] | None = None,
        include_in_schema: bool = True,
        responses: dict[Any, Any] | None = None,
        response_description: str = "Successful Response",
        **kwargs: Any,
    ) -> Callable[..., Any]:
        if methods is None:
            methods = ["GET"]
        elif isinstance(methods, str):
            methods = [methods]
        full_path = self.prefix + path if self.prefix else path
        if not full_path.startswith("/"):
            full_path = "/" + full_path
        route = RouteDef(
            path=full_path,
            methods=[m.upper() for m in methods],
            endpoint=endpoint,
            status_code=status_code,
            response_model=response_model,
            tags=list(self.tags) + list(tags or []),
            summary=summary,
            description=description,
            name=name or getattr(endpoint, "__name__", "endpoint"),
            dependencies=list(self.dependencies) + [_wrap_dep(d) for d in (dependencies or [])],
            include_in_schema=include_in_schema,
            responses=responses,
            response_description=response_description,
        )
        self.routes.append(route)
        return endpoint

    def api_route(self, path: str, *, methods: list[str] | str | None = None, **kwargs: Any):
        def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
            self.add_api_route(path, func, methods=methods, **kwargs)
            return func

        return decorator

    def get(self, path: str, **kwargs: Any):
        return self.api_route(path, methods=["GET"], **kwargs)

    def post(self, path: str, **kwargs: Any):
        return self.api_route(path, methods=["POST"], **kwargs)

    def put(self, path: str, **kwargs: Any):
        return self.api_route(path, methods=["PUT"], **kwargs)

    def delete(self, path: str, **kwargs: Any):
        return self.api_route(path, methods=["DELETE"], **kwargs)

    def patch(self, path: str, **kwargs: Any):
        return self.api_route(path, methods=["PATCH"], **kwargs)

    def head(self, path: str, **kwargs: Any):
        return self.api_route(path, methods=["HEAD"], **kwargs)

    def options(self, path: str, **kwargs: Any):
        return self.api_route(path, methods=["OPTIONS"], **kwargs)

    def trace(self, path: str, **kwargs: Any):
        return self.api_route(path, methods=["TRACE"], **kwargs)

    def add_api_websocket_route(
        self,
        path: str,
        endpoint: Callable[..., Any],
        *,
        name: str | None = None,
        dependencies: list[Any] | None = None,
    ) -> Callable[..., Any]:
        full_path = self.prefix + path if self.prefix else path
        if not full_path.startswith("/"):
            full_path = "/" + full_path
        self.ws_routes.append(
            WebSocketRouteDef(
                path=full_path,
                endpoint=endpoint,
                name=name or getattr(endpoint, "__name__", "websocket"),
                dependencies=list(self.dependencies) + [_wrap_dep(d) for d in (dependencies or [])],
            )
        )
        return endpoint

    def websocket(
        self,
        path: str,
        *,
        name: str | None = None,
        dependencies: list[Any] | None = None,
    ):
        def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
            self.add_api_websocket_route(path, func, name=name, dependencies=dependencies)
            return func

        return decorator

    def include_router(
        self,
        router: "APIRouter",
        *,
        prefix: str = "",
        tags: list[str] | None = None,
        dependencies: list[Any] | None = None,
    ) -> None:
        extra_tags = list(tags or [])
        extra_deps = [_wrap_dep(d) for d in (dependencies or [])]
        for r in router.routes:
            new_path = self.prefix + (prefix or "") + r.path
            if not new_path.startswith("/"):
                new_path = "/" + new_path
            self.routes.append(
                RouteDef(
                    path=new_path,
                    methods=list(r.methods),
                    endpoint=r.endpoint,
                    status_code=r.status_code,
                    response_model=r.response_model,
                    tags=list(r.tags) + extra_tags,
                    summary=r.summary,
                    description=r.description,
                    name=r.name,
                    dependencies=list(r.dependencies) + extra_deps,
                    include_in_schema=r.include_in_schema,
                    responses=r.responses,
                    response_description=r.response_description,
                )
            )
        for wr in router.ws_routes:
            new_path = self.prefix + (prefix or "") + wr.path
            if not new_path.startswith("/"):
                new_path = "/" + new_path
            self.ws_routes.append(
                WebSocketRouteDef(
                    path=new_path,
                    endpoint=wr.endpoint,
                    name=wr.name,
                    dependencies=list(wr.dependencies) + extra_deps,
                )
            )
