import pytest

from tests import app_under_test as t


def test_ping_async(client):
    r = client.get("/ping")
    assert r.status_code == 200
    assert r.json() == {"message": "pong"}
    assert r.headers["content-type"] == "application/json"
    assert r.headers["x-middleware"] == "on"


def test_sync_endpoint(client):
    r = client.get("/sync")
    assert r.status_code == 200
    assert r.json() == {"sync": True}


def test_path_and_query(client):
    r = client.get("/items/5")
    assert r.json() == {"item_id": 5, "q": None}
    r = client.get("/items/7?q=hello")
    assert r.json() == {"item_id": 7, "q": "hello"}
    r = client.get("/items/abc")
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail[0]["loc"] == ["path", "item_id"]
    assert detail[0]["type"] == "int_parsing"


def test_typed_path_and_constraints(client):
    r = client.get("/typed/5?q=abc")
    assert r.status_code == 200
    assert r.json() == {"item_id": 5, "q": "abc"}

    r = client.get("/typed/0")
    assert r.status_code == 422
    err = r.json()["detail"][0]
    assert err["loc"] == ["path", "item_id"]
    assert err["type"] == "greater_than"

    r = client.get("/typed/5?q=a")
    assert r.status_code == 422
    err = r.json()["detail"][0]
    assert err["loc"] == ["query", "q"]
    assert err["type"] == "string_too_short"

    r = client.get("/typed/5?q=toolong")
    assert r.status_code == 422
    assert r.json()["detail"][0]["type"] == "string_too_long"


def test_post_body_model(client):
    r = client.post("/items", json={"name": "book", "price": 9.5})
    assert r.status_code == 201
    assert r.json() == {"name": "book", "price": 9.5}

    r = client.post("/items", json={"name": "book"})
    assert r.status_code == 422
    errs = {tuple(e["loc"]): e["type"] for e in r.json()["detail"]}
    assert errs[("body", "price")] == "missing"

    r = client.post("/items", json={"name": "book", "price": "abc"})
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"] == ["body", "price"]

    r = client.post("/items")
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"] == ["body"]
    assert r.json()["detail"][0]["type"] == "missing"

    r = client.post("/items", content=b"{not json", headers={"content-type": "application/json"})
    assert r.status_code == 422
    assert r.json()["detail"][0]["type"] == "json_invalid"
    assert r.json()["detail"][0]["loc"][0] == "body"


def test_post_body_embed(client):
    r = client.post("/items-embed", json={"item": {"name": "x", "price": 1}})
    assert r.status_code == 200
    assert r.json() == {"received": {"name": "x", "price": 1}}

    r = client.post("/items-embed", json={})
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"] == ["body", "item"]
    assert r.json()["detail"][0]["type"] == "missing"


def test_post_multi_body(client):
    r = client.post("/multi-body", json={"item": {"name": "a", "price": 2}, "extra": "yes"})
    assert r.status_code == 200
    assert r.json() == {"item": {"name": "a", "price": 2}, "extra": "yes"}

    r = client.post("/multi-body", json={"item": {"name": "a", "price": 2}})
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"] == ["body", "extra"]


def test_query_list(client):
    r = client.get("/query-list?tag=a&tag=b")
    assert r.json() == {"tags": ["a", "b"]}
    r = client.get("/query-list?tag=only")
    assert r.json() == {"tags": ["only"]}
    r = client.get("/query-list")
    assert r.json() == {"tags": []}


def test_header_and_nested_depends(client):
    r = client.get("/me")
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"] == ["header", "x-token"]

    r = client.get("/me", headers={"x-token": "secret"})
    assert r.status_code == 200
    assert r.json() == {"user": "admin", "token": "secret"}

    r = client.get("/me", headers={"X-Token": "case-insensitive"})
    assert r.status_code == 200
    assert r.json()["token"] == "case-insensitive"


def test_dependency_cache(client):
    t.dep_counter["n"] = 10
    r = client.get("/cached")
    assert r.json() == {"a": 11, "b": 11}
    r = client.get("/cached")
    assert r.json() == {"a": 12, "b": 12}

    t.dep_counter["n"] = 20
    r = client.get("/uncached")
    assert r.json() == {"a": 21, "b": 22}


def test_async_generator_dependency_cleanup(client):
    t.cleanup_log.clear()
    r = client.get("/session")
    assert r.json() == {"session": "session"}
    assert t.cleanup_log == ["open", "handler", "close"]


def test_sync_generator_dependency_cleanup(client):
    t.sync_cleanup.clear()
    r = client.get("/sync-session")
    assert r.json() == {"session": "sync-session"}
    assert t.sync_cleanup == ["open", "handler", "close"]


def test_route_level_dependency(client):
    t.dep_counter["n"] = 100
    r = client.get("/route-dep")
    assert r.json() == {"ok": True}
    assert t.dep_counter["n"] == 101


def test_http_exception(client):
    r = client.get("/error/404")
    assert r.status_code == 404
    assert r.json() == {"detail": "custom detail"}
    assert r.headers["x-error"] == "1"

    r = client.get("/error-dict")
    assert r.status_code == 400
    assert r.json() == {"detail": {"reason": "bad", "code": 7}}


def test_request_introspection(client):
    r = client.post(
        "/inspect/alice?q=1&q=2",
        json={"k": "v"},
        headers={"x-client": "tester", "cookie": "session=abc123"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["method"] == "POST"
    assert data["path"] == "/inspect/alice"
    assert data["name"] == "alice"
    assert data["q"] == "2"
    assert data["q_list"] == ["1", "2"]
    assert data["client_header"] == "tester"
    assert data["cookie"] == "abc123"
    assert data["body"] == {"k": "v"}
    assert data["url"].endswith("/inspect/alice?q=1&q=2")
    assert data["client_host"] == "127.0.0.1"
    assert data["state"] is None


def test_response_types(client):
    r = client.get("/json-response")
    assert r.status_code == 202
    assert r.json() == {"ok": True}
    assert r.headers["x-custom"] == "yes"
    assert r.headers["x-middleware"] == "on"

    r = client.get("/text-response")
    assert r.status_code == 200
    assert r.text == "hello"
    assert r.headers["content-type"].startswith("text/plain")

    r = client.get("/custom-response")
    assert r.status_code == 203
    assert r.content == b"raw-bytes"
    assert r.headers["content-type"] == "application/octet-stream"
    assert r.headers["x-r"] == "1"

    r = client.get("/redirect", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"] == "/ping"


def test_router_prefix_and_openapi(client):
    r = client.get("/api/hello")
    assert r.json() == {"hello": "api"}
    r = client.get("/api/items/3")
    assert r.json() == {"api_item": 3}

    r = client.get("/openapi.json")
    assert r.status_code == 200
    schema = r.json()
    assert schema["openapi"] == "3.1.0"
    assert schema["info"]["title"] == "Test App"
    assert "/api/hello" in schema["paths"]
    assert "/typed/{item_id}" in schema["paths"]
    assert schema["paths"]["/api/hello"]["get"]["tags"] == ["api"]
    op = schema["paths"]["/items/{item_id}"]["get"]
    assert op["parameters"][0]["name"] == "item_id"
    assert op["parameters"][0]["in"] == "path"
    assert op["parameters"][0]["required"] is True
    assert "requestBody" in schema["paths"]["/items"]["post"]
    assert "Item" in schema["components"]["schemas"]

    r = client.get("/docs")
    assert r.status_code == 200
    assert "swagger-ui" in r.text
    r = client.get("/redoc")
    assert r.status_code == 200
    assert "redoc" in r.text


def test_lifespan_events(client):
    assert t.lifespan_events[0] == "startup"
    assert client.get("/state").json() == {"value": "hello-state"}


def test_404_and_405(client):
    r = client.get("/does-not-exist")
    assert r.status_code == 404
    assert r.json() == {"detail": "Not Found"}

    r = client.delete("/ping")
    assert r.status_code == 405
    assert r.json() == {"detail": "Method Not Allowed"}
