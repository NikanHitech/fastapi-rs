def test_static_files(client):
    r = client.get("/static/hello.txt")
    assert r.status_code == 200
    assert r.text == "hello static\n"
    assert r.headers["content-type"].startswith("text/plain")

    r = client.get("/static/data.json")
    assert r.status_code == 200
    assert r.json() == {"ok": True}
    assert r.headers["content-type"].startswith("application/json")

    r = client.get("/static")
    assert r.status_code == 200
    assert r.text.strip() == "<h1>index</h1>"
    assert r.headers["content-type"].startswith("text/html")

    r = client.get("/static/missing.txt")
    assert r.status_code == 404

    r = client.get("/static/%2e%2e%2fapp_under_test.py")
    assert r.status_code == 404

    schema = client.get("/openapi.json").json()
    assert not any(p.startswith("/static") for p in schema["paths"])


def test_cors_simple_request(client):
    r = client.get("/ping", headers={"origin": "https://example.com"})
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "https://example.com"
    assert r.headers["access-control-allow-credentials"] == "true"
    assert r.headers["access-control-expose-headers"] == "x-total"
    assert "Origin" in r.headers["vary"]
    assert r.headers["x-middleware"] == "on"

    r = client.get("/ping", headers={"origin": "https://evil.example"})
    assert r.status_code == 200
    assert "access-control-allow-origin" not in r.headers

    r = client.get("/ping")
    assert "access-control-allow-origin" not in r.headers


def test_cors_preflight(client):
    r = client.options(
        "/ping",
        headers={
            "origin": "https://example.com",
            "access-control-request-method": "POST",
            "access-control-request-headers": "content-type, x-token",
        },
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "https://example.com"
    assert "POST" in r.headers["access-control-allow-methods"]
    assert "x-token" in r.headers["access-control-allow-headers"]
    assert r.headers["access-control-max-age"] == "123"
    assert r.headers["access-control-allow-credentials"] == "true"

    r = client.options(
        "/ping",
        headers={
            "origin": "https://example.com",
            "access-control-request-method": "DELETE",
        },
    )
    assert r.status_code == 400

    r = client.options(
        "/ping",
        headers={
            "origin": "https://example.com",
            "access-control-request-method": "POST",
            "access-control-request-headers": "x-evil",
        },
    )
    assert r.status_code == 400

    r = client.options(
        "/ping",
        headers={
            "origin": "https://evil.example",
            "access-control-request-method": "POST",
        },
    )
    assert r.status_code == 400

    # OPTIONS without CORS preflight headers still returns 405.
    r = client.options("/ping")
    assert r.status_code == 405
    assert r.json() == {"detail": "Method Not Allowed"}


def test_openapi_dependency_parameters_and_responses(client):
    schema = client.get("/openapi.json").json()

    me_op = schema["paths"]["/me"]["get"]
    params = {(p["name"], p["in"]) for p in me_op.get("parameters", [])}
    assert ("x-token", "header") in params

    op = schema["paths"]["/responses"]["get"]
    assert op["responses"]["200"]["description"] == "The item"
    assert op["responses"]["404"]["description"] == "Not found"
    assert op["responses"]["403"]["description"] == "Forbidden"
    ref = op["responses"]["404"]["content"]["application/json"]["schema"]["$ref"]
    assert ref == "#/components/schemas/ErrorOut"
    assert "ErrorOut" in schema["components"]["schemas"]
