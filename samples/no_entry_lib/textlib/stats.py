"""Count things in text."""

from collections import Counter

from textlib.clean import normalise


def word_count(text: str) -> int:
    """How many words the text has."""
    return len(_tokenise(text))


def top_words(text: str, n: int = 5) -> list[str]:
    """The n most common words."""
    return [word for word, _ in Counter(_tokenise(text)).most_common(n)]


def _tokenise(text: str) -> list[str]:
    """Split clean, lower-case text into words."""
    return normalise(text).lower().split()


def _never_called() -> None:
    """Nothing calls this either."""
