"""OpenAPI 3.1 schema generation and docs HTML (Swagger UI / ReDoc)."""
from __future__ import annotations

import inspect
import re
from typing import Any

from pydantic import TypeAdapter

_PATH_CONV_RE = re.compile(r"\{([^}:]+)(?::[^}]+)?\}")


def _openapi_path(path: str) -> str:
    return _PATH_CONV_RE.sub(r"{\1}", path)


def _rewrite_refs(obj: Any) -> Any:
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if k == "$defs":
                continue
            out[k] = _rewrite_refs(v)
        return out
    if isinstance(obj, list):
        return [_rewrite_refs(x) for x in obj]
    if isinstance(obj, str) and obj.startswith("#/$defs/"):
        return "#/components/schemas/" + obj[len("#/$defs/"):]
    return obj


def _hoist(schema: dict[str, Any], components: dict[str, Any]) -> dict[str, Any]:
    schema = dict(schema)
    defs = schema.pop("$defs", None)
    if defs:
        for name, sub in defs.items():
            components.setdefault(name, _rewrite_refs(sub))
    return _rewrite_refs(schema)


def _model_schema(schema: dict[str, Any], components: dict[str, Any]) -> dict[str, Any]:
    """Hoist a top-level Pydantic model schema into components and return a $ref."""
    schema = dict(schema)
    defs = schema.pop("$defs", None)
    if defs:
        for name, sub in defs.items():
            components.setdefault(name, _rewrite_refs(sub))
    schema = _rewrite_refs(schema)
    title = schema.get("title")
    if (
        title
        and "$ref" not in schema
        and ("properties" in schema or "enum" in schema or schema.get("type") == "object")
        and not schema.get("additionalProperties")
    ):
        components.setdefault(title, schema)
        return {"$ref": f"#/components/schemas/{title}"}
    return schema


def _clean_doc(func: Any) -> str:
    doc = inspect.getdoc(func) or ""
    lines = doc.splitlines()
    out: list[str] = []
    for line in lines:
        if line.strip().startswith(("Args:", "Returns:", "Raises:")):
            break
        out.append(line)
    return "\n".join(out).strip()


def _default_summary(name: str) -> str:
    return name.replace("_", " ").title()


def build_openapi_schema(app: Any) -> dict[str, Any]:
    schema: dict[str, Any] = {
        "openapi": "3.1.0",
        "info": {"title": app.title, "version": app.version},
        "paths": {},
    }
    if getattr(app, "description", None):
        schema["info"]["description"] = app.description

    components: dict[str, Any] = {}
    paths = schema["paths"]
    uses_422 = False

    for plan in app._plans:
        if not plan.include_in_schema:
            continue
        method_key = plan.method.lower()
        path_key = _openapi_path(plan.path)
        path_item = paths.setdefault(path_key, {})
        params: list[dict[str, Any]] = []
        for pm in plan.parameters_meta:
            params.append(
                {
                    "name": pm["name"],
                    "in": pm["in"],
                    "required": bool(pm["required"]),
                    "schema": _hoist(pm["schema"], components),
                }
            )
        op: dict[str, Any] = {}
        if plan.tags:
            op["tags"] = list(plan.tags)
        op["summary"] = plan.summary or _default_summary(plan.name)
        description = plan.description or _clean_doc(plan.endpoint)
        if description:
            op["description"] = description
        op["operationId"] = f"{plan.name}_{method_key}{path_key}"
        if params:
            op["parameters"] = params
        if plan.body_meta:
            content_type_key = plan.body_meta.get("content_type", "application/json")
            op["requestBody"] = {
                "required": bool(plan.body_meta["required"]),
                "content": {
                    content_type_key: {
                        "schema": _model_schema(plan.body_meta["schema"], components)
                    }
                },
            }
        resp_schema = _model_schema(plan.response_schema, components) if plan.response_schema else {}
        responses: dict[str, Any] = {
            str(plan.status_code): {
                "description": plan.response_description,
                "content": {"application/json": {"schema": resp_schema}},
            }
        }
        for raw_status, raw_resp in (plan.responses or {}).items():
            status_key = str(raw_status)
            if isinstance(raw_resp, dict):
                entry = dict(raw_resp)
                model = entry.pop("model", None)
                if model is not None:
                    model_schema = _model_schema(TypeAdapter(model).json_schema(), components)
                    entry.setdefault("description", "Successful Response")
                    entry.setdefault(
                        "content", {"application/json": {"schema": model_schema}}
                    )
                entry.setdefault("description", "")
                responses[status_key] = entry
            else:
                model_schema = _model_schema(
                    TypeAdapter(raw_resp).json_schema(), components
                )
                responses[status_key] = {
                    "description": "Successful Response",
                    "content": {"application/json": {"schema": model_schema}},
                }
        if params or plan.body_meta:
            uses_422 = True
            responses.setdefault(
                "422",
                {
                    "description": "Validation Error",
                    "content": {
                        "application/json": {
                            "schema": {"$ref": "#/components/schemas/HTTPValidationError"}
                        }
                    },
                },
            )
        op["responses"] = responses
        path_item[method_key] = op

    if uses_422:
        components.setdefault(
            "HTTPValidationError",
            {
                "properties": {"detail": {"items": {"$ref": "#/components/schemas/ValidationError"}, "type": "array", "title": "Detail"}},
                "type": "object",
                "title": "HTTPValidationError",
            },
        )
        components.setdefault(
            "ValidationError",
            {
                "properties": {
                    "loc": {"items": {"anyOf": [{"type": "string"}, {"type": "integer"}]}, "type": "array", "title": "Location"},
                    "msg": {"type": "string", "title": "Message"},
                    "type": {"type": "string", "title": "Error Type"},
                },
                "type": "object",
                "required": ["loc", "msg", "type"],
                "title": "ValidationError",
            },
        )

    if components:
        schema["components"] = {"schemas": components}
    return schema


def swagger_ui_html(openapi_url: str, title: str) -> str:
    return f"""<!DOCTYPE html>
<html>
<head>
<link type="text/css" rel="stylesheet" href="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui.css">
<title>{title}</title>
</head>
<body>
<div id="swagger-ui"></div>
<script src="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
<script>
const ui = SwaggerUIBundle({{
    url: '{openapi_url}',
    dom_id: '#swagger-ui',
    layout: "BaseLayout",
    deepLinking: true,
    showExtensions: true,
    showCommonExtensions: true
}});
</script>
</body>
</html>
"""


def redoc_html(openapi_url: str, title: str) -> str:
    return f"""<!DOCTYPE html>
<html>
<head>
<title>{title}</title>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1">
</head>
<body>
<div id="redoc-container"></div>
<script src="https://cdn.jsdelivr.net/npm/redoc@next/bundles/redoc.standalone.js"></script>
<script>
Redoc.init('{openapi_url}', {{}}, document.getElementById('redoc-container'));
</script>
</body>
</html>
"""
