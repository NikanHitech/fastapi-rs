"""App launched as a subprocess by tests/test_workers.py."""
import os

from fastapi_rs import FastAPI, WebSocket, WebSocketDisconnect

app = FastAPI()


@app.get("/pid")
async def pid():
    return {"pid": os.getpid()}


@app.websocket("/ws/pid")
async def ws_pid(websocket: WebSocket):
    await websocket.accept()
    await websocket.send_text(str(os.getpid()))
    try:
        while True:
            msg = await websocket.receive_text()
            await websocket.send_text(f"echo:{msg}")
    except WebSocketDisconnect:
        pass


@app.get("/ping")
async def ping():
    return {"pong": True}


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=int(os.environ.get("PORT", "0")),
        workers=int(os.environ.get("WORKERS", "2")),
    )
