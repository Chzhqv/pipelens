"""Pick a handler for each category.

The handler is looked up by name at run time (a dict plus getattr), so a parser
cannot know for sure which function runs. The importer should mark these calls
as uncertain.
"""

import sys

from support_bot.answer import build_reply
from support_bot.tools import fetch_order_status, find_order_id

HANDLERS = {
    "billing": "handle_billing",
    "shipping": "handle_shipping",
}


def route(category: str, text: str) -> str:
    """Run the handler that belongs to the category."""
    name = HANDLERS.get(category, "handle_other")
    handler = getattr(sys.modules[__name__], name)
    return handler(text)


def handle_billing(text: str) -> str:
    """Answer a billing question."""
    return build_reply(text, context="The customer asks about billing.")


def handle_shipping(text: str) -> str:
    """Answer a shipping question, with the live order status."""
    order_id = find_order_id(text)
    status = fetch_order_status(order_id) if order_id else "unknown"
    return build_reply(text, context=f"Order status: {status}")


def handle_other(text: str) -> str:
    """Answer anything else."""
    return build_reply(text)
