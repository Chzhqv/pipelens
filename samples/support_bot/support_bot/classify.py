"""Decide what a ticket is about."""

from openai import OpenAI

CATEGORIES = ["billing", "shipping", "other"]

client = OpenAI()


def classify_ticket(text: str) -> str:
    """Ask a model which category a ticket belongs to."""
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        temperature=0,
        messages=[
            {"role": "system", "content": "Reply with one word: " + ", ".join(CATEGORIES)},
            {"role": "user", "content": text},
        ],
    )
    return _normalise(response.choices[0].message.content)


def _normalise(answer: str) -> str:
    """Turn the model's reply into a known category."""
    word = answer.strip().lower().rstrip(".")
    return word if word in CATEGORIES else "other"
