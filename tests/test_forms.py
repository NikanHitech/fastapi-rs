import httpx


def test_urlencoded_form(client):
    r = client.post("/form", data={"username": "alice", "age": "30"})
    assert r.status_code == 200
    assert r.json() == {"username": "alice", "age": 30}

    r = client.post("/form-default", data={"name": "bob"})
    assert r.json() == {"name": "bob", "note": "none"}

    r = client.post("/form", data={"age": "not-int"})
    assert r.status_code == 422
    detail = r.json()["detail"]
    locs = {tuple(e["loc"]): e["type"] for e in detail}
    assert locs[("body", "username")] == "missing"
    assert ("body", "age") in locs


def test_multipart_upload_with_form_field(client):
    r = client.post(
        "/upload",
        files={"file": ("hello.txt", b"hello world", "text/plain")},
        data={"note": "greeting"},
    )
    assert r.status_code == 200
    assert r.json() == {
        "filename": "hello.txt",
        "content_type": "text/plain",
        "size": 11,
        "note": "greeting",
        "content": "hello world",
    }

    r = client.post("/upload", data={"note": "no file"})
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"] == ["body", "file"]
    assert r.json()["detail"][0]["type"] == "missing"


def test_upload_bytes(client):
    r = client.post("/upload-bytes", files={"data": ("raw.bin", b"\x00abc", "application/octet-stream")})
    assert r.status_code == 200
    assert r.json() == {"size": 4, "data": "\x00abc"}


def test_upload_multiple_files(client):
    r = client.post(
        "/upload-many",
        files=[
            ("files", ("a.txt", b"AAA", "text/plain")),
            ("files", ("b.txt", b"BBB", "text/plain")),
        ],
    )
    assert r.status_code == 200
    assert r.json() == {
        "files": [
            {"filename": "a.txt", "content": "AAA"},
            {"filename": "b.txt", "content": "BBB"},
        ]
    }

    r = client.post("/upload-many", data={})
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"] == ["body", "files"]


def test_optional_upload(client):
    r = client.post("/upload-optional")
    assert r.status_code == 200
    assert r.json() == {"file": None}

    r = client.post("/upload-optional", files={"file": ("x.txt", b"xyz", "text/plain")})
    assert r.status_code == 200
    assert r.json() == {"filename": "x.txt", "content": "xyz"}


def test_cookie_param(client):
    r = client.get("/cookie")
    assert r.json() == {"session": None}

    r = client.get("/cookie", headers={"cookie": "session=abc123; other=1"})
    assert r.json() == {"session": "abc123"}


def test_openapi_documents_forms_files_and_cookies(client):
    schema = client.get("/openapi.json").json()
    form_op = schema["paths"]["/form"]["post"]
    assert "multipart/form-data" not in form_op["requestBody"]["content"]
    assert "application/x-www-form-urlencoded" in form_op["requestBody"]["content"]
    form_schema = form_op["requestBody"]["content"]["application/x-www-form-urlencoded"]["schema"]
    assert form_schema["properties"]["username"]["type"] == "string"
    assert form_schema["required"] == ["username"]

    upload_op = schema["paths"]["/upload"]["post"]
    upload_content = upload_op["requestBody"]["content"]["multipart/form-data"]["schema"]
    assert upload_content["properties"]["file"] == {"type": "string", "format": "binary"}
    assert upload_content["properties"]["note"]["type"] == "string"
    assert set(upload_content["required"]) == {"file"}

    many_op = schema["paths"]["/upload-many"]["post"]
    many_schema = many_op["requestBody"]["content"]["multipart/form-data"]["schema"]
    assert many_schema["properties"]["files"]["type"] == "array"
    assert many_schema["properties"]["files"]["items"] == {"type": "string", "format": "binary"}

    cookie_op = schema["paths"]["/cookie"]["get"]
    cookie_param = cookie_op["parameters"][0]
    assert cookie_param["in"] == "cookie"
    assert cookie_param["name"] == "session"
