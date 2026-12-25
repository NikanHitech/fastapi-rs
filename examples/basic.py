"""Phase 1 demo app.

Run:  .venv/bin/python examples/basic.py
Docs: http://127.0.0.1:8015/docs
"""
from __future__ import annotations

from fastapi_rs import Body, Depends, FastAPI, Header, HTTPException, Query, Path
from fastapi_rs import BaseModel, WebSocket, WebSocketDisconnect
from typing import Annotated


app = FastAPI(title="fastapi-rs demo", version="0.1.0", description="FastAPI-like API on a Rust core")


class Item(BaseModel):
    name: str
    price: float


ITEMS: dict[int, Item] = {}


@app.get("/ping")
async def ping():
    return {"message": "pong"}


@app.get("/items/{item_id}")
async def get_item(
    request_id: Annotated[str, Header(alias="x-request-id")],
    item_id: Annotated[int, Path(gt=0)],
    q: Annotated[str | None, Query(max_length=50)] = None,
):
    item = ITEMS.get(item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return {"item_id": item_id, "item": item, "q": q, "request_id": request_id}


@app.post("/items/{item_id}", status_code=201, response_model=Item)
async def create_item(item_id: int, item: Item):
    ITEMS[item_id] = item
    return item


@app.get("/sync")
def sync_route():
    return {"ok": True, "thread": True}


@app.websocket("/ws/{room}")
async def ws_room(websocket: WebSocket, room: str, user: str = "guest"):
    await websocket.accept()
    await websocket.send_json({"room": room, "user": user})
    try:
        while True:
            text = await websocket.receive_text()
            await websocket.send_text(f"[{room}] {user}: {text}")
    except WebSocketDisconnect:
        pass


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8015)
