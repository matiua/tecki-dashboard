"""A stand-in for the Anthropic client: returns scripted responses and records every request."""
from types import SimpleNamespace


def text(t, stop="end_turn"):
    return SimpleNamespace(stop_reason=stop, stop_details=None, content=[SimpleNamespace(type="text", text=t)])


def tool_call(name, args, call_id="t1"):
    block = SimpleNamespace(type="tool_use", id=call_id, name=name, input=args)
    return SimpleNamespace(stop_reason="tool_use", stop_details=None, content=[block])


def refusal():
    return SimpleNamespace(stop_reason="refusal", stop_details=SimpleNamespace(category="general_harms"), content=[])


class FakeClaude:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **params):
        # snapshot: the real SDK serializes the request at call time
        self.requests.append({**params, "messages": list(params.get("messages", []))})
        if not self.responses:
            raise AssertionError("unexpected extra call")
        nxt = self.responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt
