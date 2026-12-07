"""The timetable (weeks A and B), term dates and key school dates, 2026-2027.

A sample IB sixth-form timetable with made-up teachers: replace it with your own printed timetable and
your school's term-dates list. Nothing here is fetched.
Week A/B alternates by teaching week: a week with no school days (a holiday) is skipped.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from . import config
from .models import Event

# Period times, from the school's bell times (the student sent them on 4 Dec 2026).
PERIOD_TIMES_CONFIRMED = True
PERIODS: tuple[tuple[str, str, str], ...] = (
    ("P1", "08:50", "09:45"),
    ("P2", "09:50", "10:45"),
    ("P3", "11:05", "12:00"),
    ("P4", "12:05", "13:00"),
    ("P5", "14:15", "15:10"),
    ("P6", "15:15", "16:10"),
)
# Registration, break and lunch: not lessons, but the dashboard says what they are while they last.
BREAKS: tuple[tuple[str, str, str], ...] = (
    ("Регистрация", "08:30", "08:45"),
    ("Перемена", "10:45", "11:00"),
    ("Обед", "13:00", "14:00"),
    ("Регистрация", "14:00", "14:10"),
)
DAY_START = "08:30"  # AM registration
HALF_DAY_END = time(12, 0)  # last day of a term ends at noon

ANCHOR_WEEK_A = date(2026, 11, 30)  # the student said Friday 4 Dec 2026 is Week A

# (subject, teacher, room); None is a free period.
Slot = tuple[str, str, str] | None
ECON = ("Economics HL", "Mr Hale", "M21")
PHYS = ("Physics HL", "Mr Price", "S11")
BIO = ("Biology HL", "Mrs Moss", "S8")
MATHS = ("Maths An & App SL", "Mr Reed", "M11")
GERM = ("German Ab Initio", "Ms Vogel", "M18")
TOK = ("Theory of Knowledge", "Miss Lane", "M3")
ENG = ("Eng Lang & Lit SL", "Mr Shaw", "M6")
GAMES = ("Games", "Mr Cole", "")

TIMETABLE: dict[str, tuple[tuple[Slot, ...], ...]] = {  # week -> Monday..Friday -> P1..P6
    "A": (
        (GERM, ECON, MATHS, PHYS, BIO, GERM),
        (ECON, None, MATHS, ("Core", "Mrs Dean", "M26"), PHYS, TOK),
        (ECON, None, TOK, BIO, GAMES, GAMES),
        (PHYS, BIO, ENG, MATHS, None, GERM),
        (PHYS, ENG, PHYS, ECON, BIO, None),
    ),
    "B": (
        (("Eng Lang & Lit SL", "Mr Shaw", "M5"), ECON, ECON, None, BIO, PHYS),
        (ECON, GERM, MATHS, ("PSHE / RSE", "Mr Hale", "M21"), PHYS, MATHS),
        (None, None, TOK, BIO, GAMES, GAMES),
        (PHYS, BIO, ENG, None, BIO, GERM),
        (TOK, ENG, PHYS, ECON, BIO, None),
    ),
}

# Teaching days of each term, the half-term break inside it, and days off.
TERMS: tuple[tuple[str, date, date, date, date], ...] = (  # name, first day, last day, half-term off from, to
    ("Осенняя четверть", date(2026, 9, 7), date(2026, 12, 11), date(2026, 10, 17), date(2026, 11, 1)),
    ("Весенняя четверть", date(2027, 1, 6), date(2027, 3, 24), date(2027, 2, 13), date(2027, 2, 21)),
    ("Летняя четверть", date(2027, 4, 13), date(2027, 7, 9), date(2027, 5, 29), date(2027, 6, 6)),
)
DAYS_OFF = (date(2027, 5, 3),)  # bank holiday

KEY_DATES: tuple[tuple[datetime, str], ...] = tuple(
    (datetime(*when, tzinfo=config.TZ), title) for when, title in (
        ((2026, 10, 16, 16, 10), "Начало каникул (half term)"),
        ((2026, 11, 2, 8, 30), "Конец каникул, уроки"),
        ((2026, 12, 5, 10, 0), "Prizegiving (обязательно для всех)"),
        ((2026, 12, 11, 12, 0), "Конец четверти"),
        ((2027, 1, 6, 8, 30), "Начало весенней четверти"),
        ((2027, 2, 12, 16, 10), "Начало каникул (half term)"),
        ((2027, 2, 22, 8, 30), "Конец каникул, уроки"),
        ((2027, 3, 24, 12, 0), "Конец четверти"),
        ((2027, 4, 13, 8, 30), "Начало летней четверти"),
        ((2027, 4, 23, 9, 0), "Начало экзаменов IB (предварительно)"),
        ((2027, 5, 3, 9, 0), "Bank Holiday, уроков нет"),
        ((2027, 5, 28, 16, 10), "Начало каникул (half term)"),
        ((2027, 6, 7, 8, 30), "Конец каникул, уроки"),
        ((2027, 7, 5, 9, 0), "Результаты IB (предварительно)"),
        ((2027, 7, 9, 12, 0), "Конец учебного года"),
    )
)


@dataclass(frozen=True)
class Lesson:
    period: str
    start: datetime
    end: datetime
    subject: str  # "" for a free period
    teacher: str = ""
    room: str = ""

    @property
    def free(self) -> bool:
        return not self.subject


def _term(day: date) -> tuple[str, date, date, date, date] | None:
    return next((t for t in TERMS if t[1] <= day <= t[2]), None)


def is_school_day(day: date) -> bool:
    term = _term(day)
    if term is None or day.weekday() >= 5 or day in DAYS_OFF:
        return False
    return not term[3] <= day <= term[4]


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _teaching_week(monday: date) -> bool:
    return any(is_school_day(monday + timedelta(days=i)) for i in range(5))


def week_letter(day: date) -> str | None:
    """A or B for a school day, counting only weeks that have lessons; None on days off."""
    if not is_school_day(day):
        return None
    target, anchor = _monday(day), ANCHOR_WEEK_A
    step = timedelta(days=7) if target >= anchor else timedelta(days=-7)
    count, week = 0, anchor
    while week != target:
        week += step
        if _teaching_week(week):
            count += 1
    return "A" if count % 2 == 0 else "B"


def _at(day: date, clock: str) -> datetime:
    hour, minute = clock.split(":")
    return datetime.combine(day, time(int(hour), int(minute)), tzinfo=config.TZ)


def lessons(day: date) -> list[Lesson]:
    """Periods P1-P6 of a school day; free periods included. The last day of a term ends at noon."""
    letter = week_letter(day)
    if letter is None:
        return []
    term = _term(day)
    out = []
    for (period, start, end), slot in zip(PERIODS, TIMETABLE[letter][day.weekday()]):
        begins = _at(day, start)
        if term and day == term[2] and begins.time() >= HALF_DAY_END:
            break
        subject, teacher, room = slot or ("", "", "")
        out.append(Lesson(period, begins, _at(day, end), subject, teacher, room))
    return out


def breaks(day: date) -> list[tuple[str, datetime, datetime]]:
    """Registration, break and lunch of a school day; the last day of a term ends at noon."""
    if week_letter(day) is None:
        return []
    term = _term(day)
    return [
        (name, _at(day, start), _at(day, end)) for name, start, end in BREAKS
        if not (term and day == term[2] and _at(day, start).time() >= HALF_DAY_END)
    ]


def next_break(day: date) -> tuple[str, date] | None:
    """The next holiday that starts after this day: (name, first day off)."""
    starts = [(ht_from, "half term") for _, _, _, ht_from, _ in TERMS]
    starts += [(last + timedelta(days=1), "каникулы") for _, _, last, _, _ in TERMS]
    ahead = sorted(x for x in starts if x[0] > day)
    return (ahead[0][1], ahead[0][0]) if ahead else None


def back_to_school(day: date) -> date | None:
    """When lessons start again, if this day is not a school day."""
    probe = day
    for _ in range(120):
        probe += timedelta(days=1)
        if is_school_day(probe):
            return probe
    return None


class SchoolDatesSource:
    """Key school dates as calendar events, so they show up with the rest of the calendar."""

    name = "Школа: даты"

    def fetch(self, now: datetime, days: int = config.DEADLINE_WINDOW_DAYS) -> tuple[Event, ...]:
        today = now.astimezone(config.TZ).date()
        horizon = today + timedelta(days=days)
        return tuple(Event(title, when) for when, title in KEY_DATES if today <= when.date() <= horizon)
