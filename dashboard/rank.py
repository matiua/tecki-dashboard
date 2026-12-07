"""Rule-based sorting: deadlines and the top-5 "Сегодня" actions. No AI involved."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from . import config
from .classify import ANNOUNCEMENT, ASSIGNMENT, LETTER, SortedMail, group
from .models import Deadline, Event, SummaryData

DEADLINE_WORDS = re.compile(
    r"(?i)\b(deadline|due|submit|submission|exam|test|ia|ee|tok)\b|срок|дедлайн|сдать|сдача|экзамен"
)
ACTION_WORDS = re.compile(
    r"(?i)\b(deadline|due|submit|reminder|required|action|urgent|register|sign up|bring|complete|attend|return)\b"
    r"|срок|сдать|напомина|срочно|принести|записаться|зарегистр"
)


def is_deadline_event(event: Event) -> bool:
    return event.source == "classroom" or bool(DEADLINE_WORDS.search(event.title))


def deadlines(events: tuple[Event, ...] | None, today: date) -> list[Deadline]:
    """Calendar events that look like deadlines within the window, earliest first."""
    horizon = today + timedelta(days=config.DEADLINE_WINDOW_DAYS)
    found = [
        Deadline(title=e.title, due=e.day, url=e.url)
        for e in events or ()
        if is_deadline_event(e) and today <= e.day <= horizon
    ]
    return sorted(found, key=lambda d: (d.due, d.title))


def _clock(event: Event) -> str:
    return event.start.strftime("%H:%M") if isinstance(event.start, datetime) else "весь день"


def _school_action(mail: SortedMail) -> str:
    where = mail.course or mail.who
    return f"{where}: {mail.title}" if where else mail.title


def today_actions(data: SummaryData) -> list[str]:
    """At most five things to do today, most concrete first."""
    today = data.now.astimezone(config.TZ).date()
    tomorrow = today + timedelta(days=1)
    candidates: list[str] = []

    candidates += [f"{_clock(e)} {e.title}" for e in (data.events or ()) if e.day == today]
    candidates += [
        f"{'Сегодня' if d.due == today else 'Завтра'} срок: {d.title}"
        for d in deadlines(data.events, today)
        if d.due in (today, tomorrow)
    ]
    if data.mail:
        groups = group(data.mail.school)
        candidates += [f"Задание: {_school_action(m)}" for m in groups.get(ASSIGNMENT, [])][:2]
        candidates += [
            f"Ответить: {m.sender} · {m.subject}" for m in data.mail.personal if "Urgent" in m.labels
        ][:2]
        asks = [
            m for kind in (ANNOUNCEMENT, LETTER) for m in groups.get(kind, [])
            if ACTION_WORDS.search(m.title if kind == ANNOUNCEMENT else f"{m.title} {m.item.snippet}")
        ]
        candidates += [_school_action(m) for m in asks][:2]

    unique: list[str] = []
    for line in candidates:
        if line not in unique:
            unique.append(line)
    return unique[: config.TODAY_MAX_ACTIONS]
