"""Plain keyword search over the FAQ list."""

import json
from pathlib import Path

FAQ_PATH = Path(__file__).with_name("faq.json")


def load_faq() -> list[dict]:
    """Read the FAQ entries from disk."""
    return json.loads(FAQ_PATH.read_text())


def search(question: str, top_k: int = 2) -> list[dict]:
    """Return the FAQ entries that share the most words with the question."""
    words = set(question.lower().split())
    scored = []
    for entry in load_faq():
        score = len(words & set(entry["question"].lower().split()))
        if score:
            scored.append((score, entry))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [entry for _, entry in scored[:top_k]]
