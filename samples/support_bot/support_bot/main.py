"""Command line entry point of the support bot."""

import sys

from support_bot.classify import classify_ticket
from support_bot.router import route


def handle_ticket(text: str) -> str:
    """Classify one ticket and send it to the right handler."""
    category = classify_ticket(text)
    return route(category, text)


def main() -> None:
    """Read a ticket from the command line and print the reply."""
    text = " ".join(sys.argv[1:]) or "Where is my order 1234?"
    print(handle_ticket(text))


if __name__ == "__main__":
    main()
