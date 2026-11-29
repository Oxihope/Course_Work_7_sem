"""A second sample FastAPI application for the run-history demo."""

from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="Inventory API", version="1.0.0")


class StockItem(BaseModel):
    sku: str
    quantity: int


@app.get("/stock", response_model=list[StockItem])
async def list_stock() -> list[StockItem]:
    """Возвращает остатки на складе."""
    return [StockItem(sku="SKU-1", quantity=10)]


@app.get("/stock/{sku}", response_model=StockItem)
async def get_stock(sku: str) -> StockItem:
    """Возвращает остаток по артикулу."""
    return StockItem(sku=sku, quantity=10)
