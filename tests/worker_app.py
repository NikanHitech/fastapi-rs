"""App launched as a subprocess by tests/test_workers.py."""
import os

from fastapi_rs import FastAPI

app = FastAPI()


@app.get("/pid")
async def pid():
    return {"pid": os.getpid()}


@app.get("/ping")
async def ping():
    return {"pong": True}


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=int(os.environ.get("PORT", "0")),
        workers=int(os.environ.get("WORKERS", "2")),
    )
