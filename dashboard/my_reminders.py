"""The student's own reminders ("напомни в 18:00 доделать IA") and train reminders.

Kept in Redis as one small JSON list; a cron every 5 minutes sends the ones that are due.
Nothing here touches mail or the calendar: the calendar is only read to find trains.
"""
from __future__ import annotations

import hashlib
import json
import logging
import secrets
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Callable

from . import config
from .sanitize import esc
from .store import Store

log = logging.getLogger("dashboard")

KEY = "reminders"
MAX_ACTIVE = 30
MAX_AHEAD_DAYS = 60
MAX_TEXT = 300
SENT_TTL = 2 * 24 * 3600
TRIP_SCAN_TTL = 3600  # look for trains in the calendar once an hour
TRIP_KEY_TTL = 4 * 24 * 3600


@dataclass(frozen=True)
class Reminder:
    id: str
    text: str
    at: str  # ISO time with offset
    url: str = ""  # optional button
    label: str = ""

    @property
    def when(self) -> datetime:
        return datetime.fromisoformat(self.at)


class ReminderError(ValueError):
    """The reminder can't be set; the message goes back to the student."""


def parse_when(raw: str, now: datetime) -> datetime:
    """'2026-12-05 18:00' or '2026-12-05T18:00' in London time."""
    try:
        at = datetime.fromisoformat(str(raw).strip().replace(" ", "T"))
    except ValueError:
        raise ReminderError("Не понял время. Нужно «ГГГГ-ММ-ДД ЧЧ:ММ» по Лондону.") from None
    if at.tzinfo is None:
        at = at.replace(tzinfo=config.TZ)
    if at <= now:
        raise ReminderError("Это время уже прошло.")
    if at > now + timedelta(days=MAX_AHEAD_DAYS):
        raise ReminderError(f"Можно не дальше чем на {MAX_AHEAD_DAYS} дней вперёд.")
    return at


class Reminders:
    def __init__(self, store: Store):
        self._store = store

    def all(self) -> list[Reminder]:
        try:
            raw = json.loads(self._store.get(KEY) or "[]")
            items = [Reminder(**r) for r in raw if isinstance(r, dict)]
        except (ValueError, TypeError):
            log.warning("reminders list unreadable, starting empty")
            items = []
        return sorted(items, key=lambda r: r.at)

    def _save(self, items: list[Reminder]) -> None:
        self._store.set(KEY, json.dumps([asdict(r) for r in items], ensure_ascii=False))

    def add(self, text: str, at: datetime, url: str = "", label: str = "") -> Reminder:
        text = " ".join(str(text).split())[:MAX_TEXT]
        if not text:
            raise ReminderError("О чём напомнить?")
        items = self.all()
        if len(items) >= MAX_ACTIVE:
            raise ReminderError(f"Уже {MAX_ACTIVE} напоминаний. Удалите старые.")
        reminder = Reminder(secrets.token_hex(3), text, at.astimezone(config.TZ).isoformat(), url, label)
        self._save(items + [reminder])
        return reminder

    def cancel(self, reminder_id: str) -> Reminder | None:
        items = self.all()
        found = next((r for r in items if r.id == reminder_id), None)
        if found:
            self._save([r for r in items if r.id != reminder_id])
        return found

    def take_due(self, now: datetime) -> list[Reminder]:
        """Removes and returns what is due. Each one is claimed once, even if two ticks overlap."""
        items = self.all()
        due = [r for r in items if r.when <= now]
        if not due:
            return []
        self._save([r for r in items if r.when > now])
        return [r for r in due if self._store.set_nx(f"rem-sent:{r.id}", "1", SENT_TTL)]


def human_when(at: datetime, now: datetime) -> str:
    local, today = at.astimezone(config.TZ), now.astimezone(config.TZ).date()
    days = (local.date() - today).days
    day = {0: "сегодня", 1: "завтра"}.get(days, local.strftime("%d.%m"))
    return f"{day} в {local.strftime('%H:%M')}"


def list_text(items: list[Reminder], now: datetime) -> str:
    if not items:
        return "Напоминаний нет. Напиши, например: «напомни в 18:00 доделать IA»."
    lines = [f"• {human_when(r.when, now)}: {esc(r.text)}" for r in items]
    return "⏰ <b>Напоминания</b>\n" + "\n".join(lines) + "\n\n<i>Чтобы убрать, напишите «убери напоминание про …».</i>"


def schedule_trips(reminders: Reminders, store: Store, events: tuple, now: datetime) -> int:
    """Adds train reminders for the next two days, each only once."""
    from .trips import trip_reminders, trips_between

    today = now.astimezone(config.TZ).date()
    added = 0
    for trip in trips_between(events, today, today + timedelta(days=2)):
        for n, (at, text) in enumerate(trip_reminders(trip, now)):
            key = hashlib.sha256(f"{trip.title}|{trip.departs.isoformat()}|{n}".encode()).hexdigest()[:20]
            if store.set_nx(f"trip-rem:{key}", "1", TRIP_KEY_TTL):
                reminders.add(text, at, url=trip.board_url, label="🚆 Табло поездов")
                added += 1
    return added


def run_tick(
    store: Store,
    send: Callable[[str, list[list[dict[str, str]]]], None],
    now: datetime,
    events: Callable[[], tuple] | None = None,
) -> str:
    reminders = Reminders(store)
    trips = 0
    if events is not None and store.set_nx("trip-scan", "1", TRIP_SCAN_TTL):
        try:
            trips = schedule_trips(reminders, store, events(), now)
        except Exception as exc:  # noqa: BLE001 - the calendar being down must not stop reminders
            log.warning("trip scan failed (%s)", type(exc).__name__)
    sent = 0
    for r in reminders.take_due(now):
        late = now - r.when > timedelta(minutes=30)
        text = f"⏰ {esc(r.text)}" + (f"\n<i>(было на {human_when(r.when, now)})</i>" if late else "")
        try:
            send(text, [[{"text": r.label or "Открыть", "url": r.url}]] if r.url else [])
            sent += 1
        except Exception as exc:  # noqa: BLE001 - put it back so the next tick tries again
            log.warning("reminder send failed (%s)", type(exc).__name__)
            reminders.add(r.text, now + timedelta(minutes=5), r.url, r.label)
    return f"sent:{sent} trips:{trips}"
