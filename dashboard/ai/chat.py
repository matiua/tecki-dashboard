"""Chat glue: short-lived history and turning the agent's light markdown into Telegram HTML."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, replace
from typing import Any, Callable

from ..links import take_markers
from ..sanitize import esc
from ..store import Store
from ..cards.build import take_card
from .agent import Image, Turn, ask
from .memory import Notes, Outbox, context_text
from .tools import ToolBox

HISTORY_TTL = 6 * 3600  # a conversation is forgotten after 6 quiet hours
HISTORY_KEEP = 6
REPLY_QUOTE = 800
_BOLD = re.compile(r"\*\*(.+?)\*\*", re.S)


def to_telegram_html(answer: str) -> str:
    """Escape everything, then allow only **bold** and "- " bullets."""
    safe = esc(answer)
    safe = _BOLD.sub(r"<b>\1</b>", safe)
    return "\n".join("• " + line[2:] if line.startswith("- ") else line for line in safe.split("\n"))


class ChatMemory:
    def __init__(self, store: Store, chat_id: int):
        self._store = store
        self._key = f"chat:{chat_id}"

    def load(self) -> tuple[Turn, ...]:
        try:
            raw = json.loads(self._store.get(self._key) or "[]")
            return tuple(Turn(str(t["q"]), str(t["a"])) for t in raw if isinstance(t, dict))
        except (ValueError, KeyError, TypeError):
            return ()

    def save(self, turns: tuple[Turn, ...]) -> None:
        data = [{"q": t.question, "a": t.answer} for t in turns[-HISTORY_KEEP:]]
        self._store.set_ex(self._key, json.dumps(data, ensure_ascii=False), HISTORY_TTL)

    def clear(self) -> None:
        self._store.delete(self._key)


PHOTO_QUESTION = "Разбери фото: какие задания и сроки, что сделать."


@dataclass(frozen=True)
class Reply:
    """A chat answer: Telegram HTML and URL buttons (Gmail, Classroom) under it."""

    html: str
    buttons: list[list[dict[str, str]]] = field(default_factory=list)
    card: str | None = None  # a card to draw (cards.build), its caption is html


def reply_block(reply_to: str) -> str:
    text = " ".join(reply_to.split())[:REPLY_QUOTE]
    return f"<reply_to>\nУченик отвечает на это сообщение:\n{text}\n</reply_to>" if text else ""


def make_asker(store: Store, chat_id: int, box: ToolBox, client: Any) -> Callable[..., Reply]:
    """Returns ask(question, image=None, reply_to="") -> Reply, remembering the conversation for a while.

    A photo is sent to Claude once; the history keeps only "[фото] caption" and the answer.
    reply_to is the text of the message the student replied to (swipe-to-reply), if any.
    """
    memory = ChatMemory(store, chat_id)
    outbox = Outbox(store)
    if box.notes is None:
        box = replace(box, notes=Notes(store))
    notes = box.notes

    def run(question: str, image: Image | None = None, reply_to: str = "") -> Reply:
        history = memory.load()
        question = question.strip() or (PHOTO_QUESTION if image else "")
        now = box.now()
        context = "\n".join(x for x in (context_text(now, outbox, notes), reply_block(reply_to)) if x)
        answer = ask(question, history, box, client, image=image, context=context)
        remembered = f"[фото] {question}" if image else question
        if reply_to:
            remembered = f"[в ответ на: {' '.join(reply_to.split())[:200]}] {remembered}"
        memory.save(history + (Turn(remembered[:1200], answer),))
        text, card = take_card(answer)
        text, buttons = take_markers(text)
        return Reply(to_telegram_html(text), buttons, card)

    return run
