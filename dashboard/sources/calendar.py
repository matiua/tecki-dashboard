"""Google Calendar, read-only: events for the next 14 days."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import quote

from .. import config
from ..models import Event
from ..sanitize import clean_mail_text
from .google import GoogleClient

API = "https://www.googleapis.com/calendar/v3/calendars"
TITLE_MAX = 80
MAX_EVENTS = 100


def calendar_ids() -> tuple[str, ...]:
    raw = config.get_secret("GOOGLE_CALENDAR_IDS", required=False) or "primary"
    return tuple(part.strip() for part in raw.split(",") if part.strip())


def to_event(raw: dict[str, Any]) -> Event | None:
    if raw.get("status") == "cancelled":
        return None
    start = raw.get("start", {})
    title = clean_mail_text(raw.get("summary") or "(без названия)", TITLE_MAX)
    place = clean_mail_text(raw.get("location") or "", TITLE_MAX)
    if "dateTime" in start:
        when = datetime.fromisoformat(start["dateTime"].replace("Z", "+00:00")).astimezone(config.TZ)
        return Event(title=title, start=when, all_day=False, location=place)
    if "date" in start:
        return Event(title=title, start=date.fromisoformat(start["date"]), all_day=True, location=place)
    return None


def _sort_key(event: Event) -> tuple[date, str]:
    clock = event.start.strftime("%H:%M") if isinstance(event.start, datetime) else "00:00"
    return (event.day, clock)


class CalendarSource:
    name = "Google Calendar"

    def __init__(self, client: GoogleClient, ids: tuple[str, ...] | None = None):
        self._client = client
        self._ids = ids

    def fetch(self, now: datetime, days: int = config.DEADLINE_WINDOW_DAYS) -> tuple[Event, ...]:
        start = now.astimezone(config.TZ).replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=days + 1)
        events: list[Event] = []
        for cal_id in self._ids or calendar_ids():
            resp = self._client.get(
                f"{API}/{quote(cal_id, safe='')}/events",
                {
                    "timeMin": start.isoformat(),
                    "timeMax": end.isoformat(),
                    "singleEvents": "true",
                    "orderBy": "startTime",
                    "maxResults": MAX_EVENTS,
                },
            ) or {}
            events.extend(e for e in (to_event(raw) for raw in resp.get("items", [])) if e)
        return tuple(sorted(events, key=_sort_key))
