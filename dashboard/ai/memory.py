"""What the bot remembers besides the last few questions.

- Outbox: what the bot sent on its own (urgent mail, reminders, the morning summary, task reports),
  so a reply like "сделал" to one of them makes sense to the agent.
- Notes: facts the student told about himself ("хожу на rowing по средам") and things he marked as
  done ("зарегистрировался в study centre"). The agent writes them with tools, only when asked or told.
"""
from __future__ import annotations

import html
import json
import re
import secrets
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta

from .. import config
from ..store import Store

OUTBOX_KEEP = 6
OUTBOX_TTL = 2 * 24 * 3600
OUTBOX_TEXT = 600
NOTES_MAX = 60
NOTE_TEXT = 300
DONE_DAYS = 21  # "done" notes are forgotten after three weeks; facts stay
_TAG = re.compile(r"<[^>]+>")


def plain(html_text: str) -> str:
    """Telegram HTML -> one plain line."""
    text = html.unescape(_TAG.sub(" ", html_text))
    return " ".join(text.split())


class Outbox:
    def __init__(self, store: Store):
        self._store = store

    def note(self, html_text: str, now: datetime | None = None) -> None:
        text = plain(html_text)[:OUTBOX_TEXT]
        if not text:
            return
        at = (now or datetime.now(config.TZ)).isoformat()
        kept = [{"at": at, "text": text}] + self._raw()
        self._store.set_ex("outbox", json.dumps(kept[:OUTBOX_KEEP], ensure_ascii=False), OUTBOX_TTL)

    def _raw(self) -> list[dict[str, str]]:
        try:
            data = json.loads(self._store.get("outbox") or "[]")
        except ValueError:
            return []
        return [d for d in data if isinstance(d, dict) and "at" in d and "text" in d]

    def recent(self) -> list[tuple[datetime, str]]:
        out = []
        for d in self._raw():
            try:
                out.append((datetime.fromisoformat(d["at"]), str(d["text"])))
            except ValueError:
                continue
        return out


@dataclass(frozen=True)
class Note:
    id: str
    kind: str  # fact or done
    text: str
    at: str


class NoteError(ValueError):
    """A note can't be saved; the message is for the agent."""


class Notes:
    def __init__(self, store: Store):
        self._store = store

    def all(self, now: datetime | None = None) -> list[Note]:
        try:
            data = json.loads(self._store.get("notes") or "[]")
        except ValueError:
            return []
        notes = [Note(**d) for d in data if isinstance(d, dict) and set(d) == {"id", "kind", "text", "at"}]
        if now is None:
            return notes
        cutoff = now - timedelta(days=DONE_DAYS)
        return [n for n in notes if n.kind == "fact" or datetime.fromisoformat(n.at) >= cutoff]

    def _save(self, notes: list[Note]) -> None:
        self._store.set("notes", json.dumps([asdict(n) for n in notes], ensure_ascii=False))

    def add(self, kind: str, text: str, now: datetime) -> Note:
        text = " ".join(str(text).split())[:NOTE_TEXT]
        if kind not in ("fact", "done"):
            raise NoteError("kind должен быть fact или done")
        if len(text) < 3:
            raise NoteError("пустая заметка")
        notes = self.all(now)
        if any(n.text.lower() == text.lower() for n in notes):
            return next(n for n in notes if n.text.lower() == text.lower())
        note = Note(secrets.token_hex(3), kind, text, now.isoformat())
        facts = [n for n in notes if n.kind == "fact"]
        if kind == "fact" and len(facts) >= NOTES_MAX // 2:
            raise NoteError("слишком много фактов, сначала убери старые")
        self._save(([note] + notes)[:NOTES_MAX])
        return note

    def remove(self, note_id: str) -> Note | None:
        notes = self.all()
        gone = next((n for n in notes if n.id == note_id), None)
        if gone:
            self._save([n for n in notes if n.id != note_id])
        return gone


def _when(at: datetime, now: datetime) -> str:
    local = at.astimezone(config.TZ)
    day = {0: "сегодня", 1: "вчера"}.get((now.date() - local.date()).days, local.strftime("%d.%m"))
    return f"{day} {local:%H:%M}"


def context_text(now: datetime, outbox: Outbox | None, notes: Notes | None) -> str:
    """Background the agent gets with every question: what it sent itself, facts, what's done."""
    parts = []
    sent = outbox.recent() if outbox else []
    if sent:
        rows = "\n".join(f"- {_when(at, now)}: {text}" for at, text in sent)
        parts.append(f"<sent_by_bot>\nЧто ты сам присылал ученику недавно (уведомления, сводка):\n{rows}\n</sent_by_bot>")
    kept = notes.all(now) if notes else []
    facts = [n for n in kept if n.kind == "fact"]
    done = [n for n in kept if n.kind == "done"]
    if facts:
        parts.append("<facts>\nЧто ученик рассказал о себе (id: факт):\n"
                     + "\n".join(f"- {n.id}: {n.text}" for n in facts) + "\n</facts>")
    if done:
        parts.append("<done>\nЧто ученик уже отметил сделанным:\n"
                     + "\n".join(f"- {n.id}: {n.text} ({_when(datetime.fromisoformat(n.at), now)})" for n in done)
                     + "\n</done>")
    return "\n".join(parts)
