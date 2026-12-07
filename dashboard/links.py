"""Links that open Gmail and Classroom in the right Google account, and the agent's link markers.

The agent may end an answer with markers like [[mail:school:18c2f0a1b2c3d4e5|Physics IA]] or
[[classroom|Что сдать]]; they become buttons under the message. Only well-formed ids are accepted.
"""
from __future__ import annotations

import re
from urllib.parse import quote

from . import config

MAX_BUTTONS = 3
LABEL_MAX = 32
_MAIL_ID = re.compile(r"^[0-9a-f]{8,32}$")
_MARKER = re.compile(r"\[\[(mail:(school|personal):([0-9a-f]{8,32})|classroom)(?:\|([^\]\n]{1,80}))?\]\]")


def _account(mailbox: str) -> str:
    return quote(config.ACCOUNT_EMAILS.get(mailbox, ""), safe="@")


def gmail_url(mailbox: str, message_id: str) -> str | None:
    if mailbox not in config.ACCOUNT_EMAILS or not _MAIL_ID.match(message_id or ""):
        return None
    return f"https://mail.google.com/mail/?authuser={_account(mailbox)}#all/{message_id}"


def classroom_url() -> str:
    """Classroom's own "to do" list in the school account."""
    return f"https://classroom.google.com/a/not-turned-in/all?authuser={_account('school')}"


def short(text: str, limit: int = LABEL_MAX) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def button(text: str, url: str) -> dict[str, str]:
    return {"text": short(text, 48), "url": url}


def take_markers(answer: str) -> tuple[str, list[list[dict[str, str]]]]:
    """Removes link markers from the answer and returns them as button rows (one per row)."""
    rows: list[list[dict[str, str]]] = []
    seen: set[str] = set()
    for m in _MARKER.finditer(answer):
        if m.group(1) == "classroom":
            url = classroom_url()
            label = "📚 " + (m.group(4) or "Открыть в Classroom")
        else:
            url = gmail_url(m.group(2), m.group(3)) or ""
            label = "✉️ " + (m.group(4) or "Открыть в Gmail")
        if url and url not in seen and len(rows) < MAX_BUTTONS:
            seen.add(url)
            rows.append([button(label, url)])
    text = _MARKER.sub("", answer)
    return re.sub(r"[ \t]+\n", "\n", text).strip(), rows
