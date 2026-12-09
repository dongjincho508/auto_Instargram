"""Shared fakes for Claude-calling tests."""
from types import SimpleNamespace


class FakeClaude:
    """beta.messages.parse returns `items` in order; a SimpleNamespace item is returned as-is."""

    def __init__(self, items):
        self.items = list(items)
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))

    def _parse(self, **kwargs):
        self.calls.append(kwargs)
        item = self.items[len(self.calls) - 1]
        if isinstance(item, SimpleNamespace):
            return item
        return SimpleNamespace(stop_reason="end_turn", stop_details=None, parsed_output=item)
