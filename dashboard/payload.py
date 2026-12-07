"""The same summary as plain JSON for the dashboard Mini App.

Strings are plain text (already masked, not HTML-escaped): the page puts them in
with textContent only.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

from . import config
from .classify import KIND_TITLES, group
from .links import gmail_url
from .models import Event, MailItem, SummaryData, Weather
from .rank import deadlines, today_actions
from .render import WEEKDAYS, MONTHS, human_date, next_trip, plural
from .sources.weather import describe

EVENT_DAYS = 14


def _time(when: datetime) -> str:
    return when.astimezone(config.TZ).strftime("%H:%M")


def _due(due: date, today: date) -> tuple[str, str]:
    """Human text and urgency: overdue, soon (today or tomorrow), later."""
    delta = (due - today).days
    if delta < 0:
        return f"просрочено на {-delta} {plural(delta, 'день', 'дня', 'дней')}", "overdue"
    if delta == 0:
        return "сегодня", "soon"
    if delta == 1:
        return "завтра", "soon"
    return f"{due.strftime('%d.%m')}, через {delta} {plural(delta, 'день', 'дня', 'дней')}", "later"


def _event(e: Event, today: date) -> dict[str, Any]:
    if e.day == today:
        day = "Сегодня"
    elif e.day == today + timedelta(days=1):
        day = "Завтра"
    else:
        day = human_date(e.day)
    clock = "весь день" if not isinstance(e.start, datetime) else _time(e.start)
    return {"title": e.title, "day": day, "time": clock, "iso": e.day.isoformat()}


def _mail(m: MailItem) -> dict[str, Any]:
    return {"id": m.message_id, "title": m.subject, "who": m.sender, "snippet": m.snippet, "time": _time(m.received),
            "url": gmail_url(m.account or "personal", m.message_id), "acct": m.account or "personal"}


def _school_mail(data: SummaryData) -> list[dict[str, Any]]:
    if data.mail is None:
        return []
    out = []
    for kind, mails in group(data.mail.school).items():
        _, label = KIND_TITLES[kind]
        out.append({
            "kind": kind,
            "label": label,
            "items": [
                {
                    "id": m.item.message_id,
                    "url": gmail_url(m.item.account or "school", m.item.message_id),
                    "acct": m.item.account or "school",
                    "title": m.title,
                    "who": m.who,
                    "course": m.course,
                    "snippet": m.item.snippet if kind not in ("assignment", "announcement") else "",
                    "time": _time(m.item.received),
                }
                for m in mails
            ],
        })
    return out


DAY_START, DAY_END = 8, 20  # hours shown on the day ruler
WEEK_DAYS = 7  # days in the dashboard's week strip, today included
SHORT_DAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")


def _minutes(when: datetime) -> int:
    local = when.astimezone(config.TZ)
    return local.hour * 60 + local.minute


def _school(today: date) -> dict[str, Any]:
    from . import school

    brk = school.next_break(today)
    back = school.back_to_school(today)
    return {
        "week": school.week_letter(today),
        "approx": not school.PERIOD_TIMES_CONFIRMED,
        "lessons": [
            {"period": l.period, "start": _minutes(l.start), "end": _minutes(l.end), "time": _time(l.start),
             "subject": l.subject, "teacher": l.teacher, "room": l.room}
            for l in school.lessons(today)
        ],
        "breaks": [{"title": t, "start": _minutes(a), "end": _minutes(b)} for t, a, b in school.breaks(today)],
        "break_days": (brk[1] - today).days if brk else None,
        "back": f"{WEEKDAYS[back.weekday()].lower()}, {back.day} {MONTHS[back.month - 1]}" if back and not school.is_school_day(today) else None,
    }


def duplicates_lesson(e: Event, lessons: Any) -> bool:
    """A calendar invite for a lesson that the timetable already shows ("Physics lesson" during Physics HL)."""
    if not isinstance(e.start, datetime):
        return False
    title = e.title.lower()
    for l in lessons:
        word = l.subject.split()[0].lower() if l.subject else ""
        if word and word in title and l.start <= e.start < l.end:
            return True
    return False


def _days(data: SummaryData, today: date) -> list[dict[str, Any]]:
    """Today and the next six days: lessons, calendar events and a one-line summary for each."""
    from . import school
    from .cards.build import day_sub

    out = []
    for i in range(WEEK_DAYS):
        day = today + timedelta(days=i)
        lessons = school.lessons(day)
        events = [
            {"title": e.title, "time": _time(e.start) if isinstance(e.start, datetime) else ""}
            for e in data.events or () if e.day == day and not duplicates_lesson(e, lessons)
        ]
        out.append({
            "iso": day.isoformat(),
            "short": SHORT_DAYS[day.weekday()],
            "num": day.day,
            "label": f"{WEEKDAYS[day.weekday()]}, {day.day} {MONTHS[day.month - 1]}",
            "week": school.week_letter(day),
            "sub": day_sub(day),
            "lessons": [
                {"time": _time(l.start), "end": _time(l.end), "subject": l.subject, "room": l.room, "period": l.period}
                for l in lessons
            ],
            "events": events,
        })
    return out


def _ruler(data: SummaryData, today: date) -> dict[str, Any]:
    """Today on one line: timed events as marks, rain hours, the current minute."""
    now = data.now.astimezone(config.TZ)
    marks = [
        {"title": e.title, "min": e.start.astimezone(config.TZ).hour * 60 + e.start.astimezone(config.TZ).minute,
         "time": _time(e.start)}
        for e in data.events or () if isinstance(e.start, datetime) and e.day == today
    ]
    return {
        "start": DAY_START,
        "end": DAY_END,
        "now": now.hour * 60 + now.minute,
        "marks": sorted(marks, key=lambda m: m["min"]),
        "allday": [e.title for e in data.events or () if not isinstance(e.start, datetime) and e.day == today],
        "rain": list(data.weather.rain_hours) if data.weather else [],
    }


HOURS_AHEAD = 6
TAKE_FROM, TAKE_TO = 7, 18  # rain in these hours means "take an umbrella"
KIT_WORDS = re.compile(r"games|football|\bPE\b|rowing|sport|swim|матч|трениров|физкульт|футбол", re.I)
FORM_WORDS = re.compile(r"\bforms?\b|форм|consent|permission slip|подпис", re.I)


def _hours(w: Weather, now: datetime) -> list[dict[str, Any]]:
    """The next few hours: 'Сейчас', then the clock hour."""
    hour = now.hour
    ahead = [x for x in w.hours if (x.day, x.hour) >= (0, hour)][:HOURS_AHEAD]
    return [
        {"t": "Сейчас" if i == 0 and x.day == 0 and x.hour == hour else f"{x.hour:02d}",
         "deg": round(x.temp), "code": x.code, "rain": x.rain, "night": x.night}
        for i, x in enumerate(ahead)
    ]


def _tip(w: Weather) -> str:
    spans: list[tuple[int, int]] = []
    for h in w.rain_hours:
        if spans and h == spans[-1][1] + 1:
            spans[-1] = (spans[-1][0], h)
        else:
            spans.append((h, h))
    if spans:
        a, b = spans[0]
        return f"Дождь с {a}:00 до {b + 1}:00" if len(spans) == 1 else f"Дождь с {a}:00, местами до {spans[-1][1] + 1}:00"
    if w.wind_max >= 30:
        return f"Ветер до {round(w.wind_max)} км/ч"
    return describe(w.code)[1].capitalize()


def _weather(data: SummaryData) -> dict[str, Any] | None:
    w = data.weather
    if w is None:
        return None
    now = data.now.astimezone(config.TZ)
    icon, word = describe(w.code)
    rain = bool(w.rain_hours)
    current = next((x for x in w.hours if x.day == 0 and x.hour == now.hour), None)
    return {"low": round(w.low), "high": round(w.high), "icon": icon, "code": w.code, "word": "дождь" if rain else word,
            "wind": round(w.wind_max) if w.wind_max >= 30 else None,
            "now": round(current.temp) if current else None,
            "night": current.night if current else None,
            "hours": _hours(w, now), "tip": _tip(w),
            "tonight": _tonight(w)}


def _tonight(w: Weather) -> dict[str, Any] | None:
    """The evening card: how cold the night gets and whether it rains."""
    night = [x for x in w.hours if (x.day == 0 and x.hour >= 21) or (x.day == 1 and x.hour <= 6)]
    if not night:
        return None
    return {"low": round(min(x.temp for x in night)), "rain": max(x.rain for x in night)}


def _take(data: SummaryData, today: date) -> list[dict[str, str]]:
    """What to put in the bag this morning: umbrella, kit, forms. Simple rules, no AI."""
    from . import school

    out: list[dict[str, str]] = []
    w = data.weather
    wet = [h for h in (w.rain_hours if w else ()) if TAKE_FROM <= h < TAKE_TO]
    if wet:
        out.append({"kind": "umbrella", "text": "Зонт", "why": f"дождь с {wet[0]}:00"})
    texts = [l.subject for l in school.lessons(today)]
    texts += [e.title for e in data.events or () if e.day == today]
    sport = next((t for t in texts if KIT_WORDS.search(t)), None)
    if sport:
        out.append({"kind": "kit", "text": "Спортивная форма", "why": sport})
    form = next((t for t in today_actions(data) if FORM_WORDS.search(t)), None)
    if form:
        out.append({"kind": "form", "text": "Подписанная форма", "why": form})
    return out


def _take_tomorrow(data: SummaryData, today: date) -> list[dict[str, str]]:
    """The evening version: what to pack tonight for tomorrow (kit for games, a form that is due)."""
    from . import school

    day = today + timedelta(days=1)
    out: list[dict[str, str]] = []
    texts = [l.subject for l in school.lessons(day)] + [e.title for e in data.events or () if e.day == day]
    sport = next((t for t in texts if KIT_WORDS.search(t)), None)
    if sport:
        out.append({"kind": "kit", "text": "Спортивная форма", "why": sport})
    due = [d.title for d in deadlines(data.events, today) if d.due == day]
    form = next((t for t in texts + due if FORM_WORDS.search(t)), None)
    if form:
        out.append({"kind": "form", "text": "Подписанная форма", "why": form})
    return out


def _trip(data: SummaryData, today: date) -> dict[str, Any] | None:
    trip = next_trip(data, today)
    if trip is None:
        return None
    local = trip.departs.astimezone(config.TZ)
    return {"title": trip.title, "time": local.strftime("%H:%M"),
            "day": "Сегодня" if local.date() == today else "Завтра", "board": trip.board_url}


def to_payload(data: SummaryData) -> dict[str, Any]:
    today = data.now.astimezone(config.TZ).date()
    horizon = today + timedelta(days=EVENT_DAYS)
    events = data.events
    dls = deadlines(events, today)
    school = _school_mail(data)
    return {
        "date": human_date(today),
        "weekday": WEEKDAYS[today.weekday()],
        "day": f"{today.day} {MONTHS[today.month - 1]}",
        "weather": _weather(data),
        "ruler": _ruler(data, today),
        "school_day": _school(today),
        "trip": _trip(data, today),
        "take": _take(data, today),
        "take_tomorrow": _take_tomorrow(data, today),
        "days": _days(data, today),
        "updated": _time(data.now),
        "today": today_actions(data),
        "stats": {
            "assignments": sum(len(g["items"]) for g in school if g["kind"] == "assignment"),
            "school": len(data.mail.school) if data.mail else None,
            "personal": len(data.mail.personal) if data.mail else None,
            "events_today": sum(1 for e in events if e.day == today) if events is not None else None,
        },
        "deadlines": [
            dict(zip(("when", "urgency"), _due(d.due, today)), title=d.title, iso=d.due.isoformat(), **({"url": d.url} if d.url else {})) for d in dls
        ] if events is not None else None,
        "events": [_event(e, today) for e in events if today <= e.day <= horizon] if events is not None else None,
        "school": school if data.mail is not None else None,
        "personal": {
            "items": [_mail(m) for m in data.mail.personal],
            "counts": [
                {"label": config.COUNTED_LABELS.get(name, name), "n": n} for name, n in data.mail.counts
            ],
        } if data.mail is not None else None,
        "leads": None if data.leads is None else ("connected" if data.leads.connected else "not_connected"),
        "failed": list(data.failed),
    }
