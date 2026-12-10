"""A small FastAPI service that knows where orders are."""

from fastapi import FastAPI

app = FastAPI()

ORDERS = {"1234": "shipped", "5678": "waiting for payment"}


@app.get("/orders/{order_id}")
def get_order(order_id: str) -> dict:
    """Where one order is."""
    return {"order_id": order_id, "status": lookup(order_id)}


def lookup(order_id: str) -> str:
    """The status of an order, or 'unknown'."""
    return ORDERS.get(order_id, "unknown")
