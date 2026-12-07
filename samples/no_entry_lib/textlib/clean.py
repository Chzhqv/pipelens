"""Clean up raw text."""

import re


def normalise(text: str) -> str:
    """Remove tags and extra spaces."""
    return " ".join(_strip_tags(text).split())


def slugify(text: str) -> str:
    """Make a URL-friendly version of a title."""
    return normalise(text).lower().replace(" ", "-")


def _strip_tags(text: str) -> str:
    """Remove HTML tags."""
    return re.sub(r"<[^>]+>", " ", text)


def _unused_debug_dump(text: str) -> None:
    """Nothing calls this, so a map should not show it."""
    print(repr(text))
