"""Stand-in for the openai package: the classifier answers from keywords, no network."""

from types import SimpleNamespace


def _category(text):
    text = text.lower()
    if "order" in text:
        return "shipping"
    if any(word in text for word in ("bill", "invoice", "charge", "refund")):
        return "billing"
    return "other"


class _Completions:
    def create(self, model=None, messages=(), **kwargs):
        user = " ".join(m.get("content", "") for m in messages if m.get("role") == "user")
        message = SimpleNamespace(role="assistant", content=_category(user))
        return SimpleNamespace(model=model, choices=[SimpleNamespace(index=0, message=message)])


class OpenAI:
    def __init__(self, *args, **kwargs):
        self.chat = SimpleNamespace(completions=_Completions())
