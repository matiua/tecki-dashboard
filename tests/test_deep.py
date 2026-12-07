import base64
import json
from datetime import timedelta

import pytest

from dashboard.ai import deep
from dashboard.ai.deep import DEEP_TOOLS, DeepBox, run_task
from dashboard.ai.tools import ToolBox
from dashboard.models import MailItem
from dashboard.sources.deep import NotAllowed, body_text, drive_query, read_drive_file, read_letter
from tests.fake_claude import FakeClaude, text, tool_call


def b64(s):
    return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")


class FakeGoogle:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get(self, url, params=None):
        self.calls.append((url, params))
        for suffix, value in self.routes.items():
            if url.endswith(suffix):
                return value
        raise AssertionError(url)


def letter(sender, body, labels=()):
    return {
        "labelIds": list(labels),
        "payload": {
            "headers": [{"name": "From", "value": sender}, {"name": "Subject", "value": "Physics IA"}],
            "mimeType": "multipart/alternative",
            "parts": [{"mimeType": "text/plain", "body": {"data": b64(body)}}],
        },
    }


LABELS = {"labels": [{"id": "L9", "name": "Authenticator"}]}


def test_school_letter_is_read_in_full_and_masked():
    g = FakeGoogle({"/messages/abc12345": letter("Mr Smith <j.smith@school.example.org>",
                                                 "Draft due 12 Dec. Card 4111 1111 1111 1111.\n\nOn Mon, X wrote:\n> old"),
                    "/labels": LABELS})
    out = read_letter(g, "abc12345")
    assert "Draft due 12 Dec" in out["text"] and "4111 1111" not in out["text"] and "old" not in out["text"]
    assert g.calls[0][1] == {"format": "full"}


@pytest.mark.parametrize("sender, labels", [
    ("Shop <deals@shop.com>", ()),
    ("Mr Smith <j.smith@school.example.org>", ("L9",)),
    ("Fake <x@school.example.org.evil.com>", ()),
])
def test_other_letters_stay_closed(sender, labels):
    g = FakeGoogle({"/messages/abc12345": letter(sender, "secret body", labels), "/labels": LABELS})
    with pytest.raises(NotAllowed):
        read_letter(g, "abc12345")


def test_classroom_letters_can_be_read():
    g = FakeGoogle({"/messages/abc12345": letter("Ms K (Classroom) <no-reply@classroom.google.com>", "New assignment"),
                    "/labels": LABELS})
    assert "New assignment" in read_letter(g, "abc12345")["text"]


def test_bad_ids_never_reach_google():
    g = FakeGoogle({})
    with pytest.raises(NotAllowed):
        read_letter(g, "../../labels")
    with pytest.raises(NotAllowed):
        read_drive_file(g, "a/b")
    assert g.calls == []


def test_html_body_without_tags():
    payload = {"mimeType": "text/html", "body": {"data": b64("<p>Hello<br>there</p><script>x()</script>")}}
    assert body_text(payload) == "Hello\nthere"


def test_drive_query_escapes_quotes():
    q = drive_query("Physics' IA")
    assert "Physics\\'" in q and q.endswith("trashed = false")


def test_drive_doc_is_exported_and_pdf_is_refused():
    g = FakeGoogle({"/files/DOC123456789": {"name": "IA plan", "mimeType": "application/vnd.google-apps.document"},
                    "/files/DOC123456789/export": b"Research question: ..."})
    assert read_drive_file(g, "DOC123456789")["text"] == "Research question: ..."
    g2 = FakeGoogle({"/files/PDF123456789": {"name": "scan", "mimeType": "application/pdf"}})
    with pytest.raises(NotAllowed):
        read_drive_file(g2, "PDF123456789")


# ---------- the long-task loop ----------


def make_box(now, calls):
    mail = MailItem("abc12345", "Mr Smith", "Physics IA", "Draft due", now - timedelta(days=3))

    def refuse(mailbox, mid):
        calls.append(("letter", mailbox, mid))
        raise NotAllowed("closed")

    return DeepBox(
        base=ToolBox(search=lambda b, q, d: calls.append(("search", q, d)) or [("school", mail)],
                     calendar=lambda d: (), overview=lambda: {}, now=lambda: now),
        read_letter=refuse,
        search_drive=lambda q: calls.append(("drive", q)) or [{"id": "DOC123456789", "name": "IA plan"}],
        read_drive_file=lambda fid: {"name": "IA plan", "text": "RQ"},
    )


def test_task_reads_sources_then_reports(now):
    calls, steps = [], []
    claude = FakeClaude(
        tool_call("search_mail", {"mailbox": "school", "query": "IA", "days": 30}),
        tool_call("read_letter", {"mailbox": "school", "id": "abc12345"}),
        tool_call("search_drive", {"query": "IA"}),
        text("# План\n## Physics IA\n- **12 декабря** черновик (письмо Mr Smith)"),
    )
    report = run_task("найди всё по IA", make_box(now, calls), claude, steps.append)
    assert report.startswith("# План")
    assert calls == [("search", "IA", 30), ("letter", "school", "abc12345"), ("drive", "IA")]
    assert steps[0].startswith("Ищу письма") and steps[2].startswith("Ищу в Drive")
    refused = claude.requests[2]["messages"][-1]["content"][0]
    assert refused["is_error"] and refused["content"] == "closed"
    assert {t["name"] for t in claude.requests[0]["tools"]} == {t["name"] for t in DEEP_TOOLS}
    assert "start_task" not in {t["name"] for t in DEEP_TOOLS}
    assert claude.requests[0]["messages"][0]["content"].endswith("Задача: найди всё по IA")


def test_task_out_of_steps_must_write_report(now, monkeypatch):
    monkeypatch.setattr(deep, "MAX_ROUNDS", 3)
    claude = FakeClaude(
        tool_call("search_drive", {"query": "IA"}),
        tool_call("search_drive", {"query": "IA 2"}),
        text("# Итог"),
    )
    assert run_task("найди всё по IA", make_box(now, []), claude, lambda s: None) == "# Итог"
    last = claude.requests[-1]
    assert last["tool_choice"] == {"type": "none"}
    assert last["messages"][-1]["content"][-1]["type"] == "text"
    # history is only ever appended to
    first_msgs = claude.requests[1]["messages"]
    assert last["messages"][: len(first_msgs)] == first_msgs


def test_deep_tools_only_read():
    names = {t["name"] for t in DEEP_TOOLS}
    assert not any(w in n for n in names for w in ("send", "delete", "label", "modify", "reply", "trash", "create"))
    assert all(t["strict"] for t in DEEP_TOOLS)
