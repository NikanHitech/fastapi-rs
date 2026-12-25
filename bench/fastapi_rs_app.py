import os

from fastapi_rs import BaseModel, FastAPI

app = FastAPI()


class Item(BaseModel):
    name: str
    price: float


@app.get("/ping")
async def ping():
    return {"message": "pong"}


@app.get("/items/{item_id}")
async def get_item(item_id: int, q: str | None = None):
    return {"item_id": item_id, "q": q}


@app.post("/items")
async def create_item(item: Item):
    return item


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=int(os.environ.get("PORT", "8011")),
        workers=int(os.environ.get("WORKERS", "1")),
    )
