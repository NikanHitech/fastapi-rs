"""Parameter markers mirroring FastAPI's Query/Path/Body/Header/Depends."""
from __future__ import annotations

from typing import Any


class _Spec:
    __slots__ = ("default", "alias", "convert_underscores", "embed", "field_kwargs")
    kind = ""

    def __init__(
        self,
        default: Any = ...,
        *,
        alias: str | None = None,
        convert_underscores: bool = True,
        embed: bool = False,
        **field_kwargs: Any,
    ) -> None:
        self.default = default
        self.alias = alias
        self.convert_underscores = convert_underscores
        self.embed = embed
        self.field_kwargs = field_kwargs


class QuerySpec(_Spec):
    kind = "query"


class PathSpec(_Spec):
    kind = "path"


class BodySpec(_Spec):
    kind = "body"


class HeaderSpec(_Spec):
    kind = "header"


class CookieSpec(_Spec):
    kind = "cookie"


class FormSpec(_Spec):
    kind = "form"


class FileSpec(_Spec):
    kind = "file"


class DependsSpec:
    __slots__ = ("dependency", "use_cache")

    def __init__(self, dependency: Any, use_cache: bool = True) -> None:
        self.dependency = dependency
        self.use_cache = use_cache


def Query(default: Any = ..., *, alias: str | None = None, convert_underscores: bool = True, **kwargs: Any) -> Any:
    return QuerySpec(default, alias=alias, convert_underscores=convert_underscores, **kwargs)


def Path(default: Any = ..., *, alias: str | None = None, **kwargs: Any) -> Any:
    return PathSpec(default, alias=alias, **kwargs)


def Body(default: Any = ..., *, alias: str | None = None, embed: bool = False, **kwargs: Any) -> Any:
    return BodySpec(default, alias=alias, embed=embed, **kwargs)


def Header(default: Any = ..., *, alias: str | None = None, convert_underscores: bool = True, **kwargs: Any) -> Any:
    return HeaderSpec(default, alias=alias, convert_underscores=convert_underscores, **kwargs)


def Cookie(default: Any = ..., *, alias: str | None = None, **kwargs: Any) -> Any:
    return CookieSpec(default, alias=alias, **kwargs)


def Form(default: Any = ..., *, alias: str | None = None, **kwargs: Any) -> Any:
    return FormSpec(default, alias=alias, **kwargs)


def File(default: Any = ..., *, alias: str | None = None, **kwargs: Any) -> Any:
    return FileSpec(default, alias=alias, **kwargs)


def Depends(dependency: Any = None, *, use_cache: bool = True) -> Any:
    return DependsSpec(dependency, use_cache)
