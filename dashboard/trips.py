"""Train trips found in the calendar: a line in the morning message and reminders before departure."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from . import config
from .models import Event

_TRIP = re.compile(
    r"(?i)\b(train|rail|lner|transpennine|northern|station|kings? ?cross|king's cross|поезд|электричк\w*|вокзал)\b"
)
# Station names -> National Rail codes. The home station (from config) is checked first.
STATIONS: tuple[tuple[str, str], ...] = (
    config.HOME_STATION,
    (r"king'?s ?cross", "KGX"),
    (r"st\.? ?pancras", "STP"),
    (r"euston", "EUS"),
    (r"york", "YRK"),
    (r"leeds", "LDS"),
    (r"doncaster", "DON"),
    (r"manchester airport", "MIA"),
    (r"manchester", "MAN"),
    (r"newcastle", "NCL"),
    (r"edinburgh", "EDB"),
    (r"hull", "HUL"),
)
HOME_STATION = config.HOME_STATION[1]


@dataclass(frozen=True)
class Trip:
    title: str
    departs: datetime
    origin: str
    destination: str | None

    @property
    def board_url(self) -> str:
        """National Rail live departures for this route: shows delays and platform."""
        tail = f"/{self.destination}" if self.destination else ""
        return f"https://www.nationalrail.co.uk/live-trains/departures/{self.origin}{tail}/"


def _stations(text: str) -> list[tuple[int, str, bool]]:
    """(position, code, is_destination): a station right after "to", "в", "до" is where the trip goes."""
    found: dict[str, tuple[int, str, bool]] = {}
    low = text.lower()
    for pattern, code in STATIONS:
        m = re.search(pattern, low)
        if m and code not in found:
            before = low[max(0, m.start() - 4):m.start()]
            found[code] = (m.start(), code, bool(re.search(r"(\bto\s|\bв\s|\bдо\s|→|->)\s*$", before)))
    return sorted(found.values())


def as_trip(event: Event) -> Trip | None:
    text = f"{event.title} {event.location}"
    if not isinstance(event.start, datetime) or not _TRIP.search(text):
        return None
    stations = _stations(text)
    dest = next((c for _, c, is_dest in stations if is_dest), None)
    others = [c for _, c, _ in stations if c != dest]
    if dest is None and others:  # no "to": a far station is the destination, home is the origin
        dest = next((c for c in others if c != HOME_STATION), None)
        others = [c for c in others if c != dest]
    origin = others[0] if others else HOME_STATION
    if origin == dest:
        dest = None
    return Trip(event.title, event.start, origin, dest)


def trips_between(events: tuple[Event, ...] | None, start: date, end: date) -> list[Trip]:
    found = [as_trip(e) for e in events or () if start <= e.day <= end]
    return [t for t in found if t is not None]


def trip_reminders(trip: Trip, now: datetime) -> list[tuple[datetime, str]]:
    """The evening before at 20:00 and an hour before departure, if still ahead."""
    dep = trip.departs.astimezone(config.TZ)
    evening = (dep - timedelta(days=1)).replace(hour=20, minute=0, second=0, microsecond=0)
    clock = dep.strftime("%H:%M")
    out = [
        (evening, f"🚆 Завтра поезд в {clock}: {trip.title}. Глянь билет и собери вещи с вечера."),
        (dep - timedelta(hours=1), f"🚆 Через час поезд в {clock}: {trip.title}. Проверь опоздания и платформу."),
    ]
    return [(at, text) for at, text in out if at > now]
