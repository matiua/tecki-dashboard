"""Which card to draw and where its data comes from.

The chat agent asks for a card with a marker at the end of its answer, for example
[[card:day:2026-12-07]]. The card itself is drawn from real data (timetable, calendar, Open-Meteo,
reminders), never from the agent's text, so it cannot show something made up.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Callable

from .. import config, school
from ..models import Event, Forecast
from ..rank import deadlines

log = logging.getLogger("dashboard")

KINDS = ("day", "weather", "deadlines", "reminders")
MAX_DAYS_AHEAD = 14
_MARKER = re.compile(r"\[\[card:(day|weather|deadlines|reminders)(?::(\d{4}-\d{2}-\d{2}))?\]\]")


def take_card(answer: str) -> tuple[str, str | None]:
    """(answer without card markers, the first card asked for or None)."""
    found = _MARKER.search(answer)
    spec = None
    if found:
        spec = found.group(1) + (f":{found.group(2)}" if found.group(2) else "")
    return _MARKER.sub("", answer).strip(), spec


@dataclass(frozen=True)
class CardData:
    """Where cards get their data. Real sources in production, fakes in tests and the preview."""

    now: Callable[[], datetime]
    calendar: Callable[[int], tuple[Event, ...]]  # days ahead -> events from today
    forecast: Callable[[], Forecast]
    reminders: Callable[[], list[tuple[datetime, str]]]


def _plural(n: int, one: str, few: str, many: str) -> str:
    from .cards import _plural as p

    return p(n, one, few, many)


def day_sub(day: date) -> str:
    """'5 уроков, одно окно, первый Physics HL в ≈08:45' or why there are no lessons."""
    lessons = school.lessons(day)
    real = [l for l in lessons if not l.free]
    if not real:
        back = school.back_to_school(day)
        if day.weekday() >= 5 and back and (back - day).days <= 2:
            return "Выходной"
        if back:
            return f"Уроков нет, снова с {back.day:02d}.{back.month:02d}"
        return "Уроков нет"
    free = len(lessons) - len(real)
    windows = {0: "окон нет", 1: "одно окно"}.get(free, f"{free} {_plural(free, 'окно', 'окна', 'окон')}")
    mark = "" if school.PERIOD_TIMES_CONFIRMED else "≈"
    first = real[0]
    tail = ", до обеда" if day in {t[2] for t in school.TERMS} else ""
    return (f"{len(real)} {_plural(len(real), 'урок', 'урока', 'уроков')}, {windows}, "
            f"первый {first.subject} в {mark}{first.start:%H:%M}{tail}")


def make_card(spec: str, data: CardData) -> bytes | None:
    """PNG bytes for a card spec like 'weather' or 'day:2026-12-07'; None if it can't be drawn."""
    from .cards import day_card, deadlines_card, lesson_rows, reminders_card, weather_card

    kind, _, arg = spec.partition(":")
    now = data.now().astimezone(config.TZ)
    today = now.date()
    if kind == "weather":
        return weather_card(data.forecast(), now)
    if kind == "deadlines":
        return deadlines_card(deadlines(data.calendar(config.DEADLINE_WINDOW_DAYS), today), today, _today_art(data, now))
    if kind == "reminders":
        return reminders_card(sorted(data.reminders()), now, _today_art(data, now))
    if kind != "day":
        return None
    try:
        day = date.fromisoformat(arg) if arg else today
    except ValueError:
        day = today
    if not 0 <= (day - today).days <= MAX_DAYS_AHEAD:
        day = today
    events = [e for e in data.calendar((day - today).days) if e.day == day]
    wx = None
    if (day - today).days <= 6:
        try:
            wx = next((d for d in data.forecast().days if d.day == day), None)
        except Exception as exc:  # noqa: BLE001 - the card is still useful without weather
            log.warning("card weather failed (%s)", type(exc).__name__)
    rows = lesson_rows(school.lessons(day), events)
    return day_card(day, rows, now, week=school.week_letter(day), sub=day_sub(day),
                    approximate=not school.PERIOD_TIMES_CONFIRMED, wx=wx)


def _today_art(data: CardData, now: datetime) -> str:
    """The header picture for list cards: today's weather in the home town, or a calm grey day."""
    from .cards import is_night
    from .draw import scene

    try:
        return scene(data.forecast().days[0].code, is_night(now))
    except Exception as exc:  # noqa: BLE001 - a picture is decoration, never a reason to fail
        log.warning("card art weather failed (%s)", type(exc).__name__)
        return "night" if is_night(now) else "cloudy"


def default_card_data(now: Callable[[], datetime], calendar: Callable[[int], tuple[Event, ...]],
                      reminders: Callable[[], list[tuple[datetime, str]]]) -> CardData:
    from ..sources.weather import WeatherSource

    return CardData(now=now, calendar=calendar, forecast=lambda: WeatherSource().forecast(now(), 7),
                    reminders=reminders)

