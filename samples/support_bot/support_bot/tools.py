"""Calls to other services."""

import re

import requests

ORDER_API = "https://api.example.com/orders/"


def find_order_id(text: str) -> str:
    """Pick the first number out of a ticket."""
    match = re.search(r"\d+", text)
    return match.group(0) if match else ""


def fetch_order_status(order_id: str) -> str:
    """Ask the order service where an order is."""
    response = requests.get(ORDER_API + order_id, timeout=10)
    response.raise_for_status()
    return response.json()["status"]
