"""Stand-in for the anthropic package: a fixed, friendly reply, no network."""

from types import SimpleNamespace


class _Messages:
    def create(self, model=None, max_tokens=None, system=None, messages=(), **kwargs):
        text = "Thanks for writing to us. (Offline stand-in reply: no model was called.)"
        return SimpleNamespace(model=model, content=[SimpleNamespace(type="text", text=text)])


class Anthropic:
    def __init__(self, *args, **kwargs):
        self.messages = _Messages()
