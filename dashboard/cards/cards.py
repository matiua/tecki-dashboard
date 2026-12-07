"""The four chat cards: a school day, the weather, deadlines, reminders. Each returns PNG bytes.

They look like the Mini App (B2): system grey page, white rounded cards, the same 3D icons
(subjects, weather) and iOS-like type. They take plain data (no network), so tests and the local
preview can draw them from fakes.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from PIL import ImageDraw

from .. import config
from ..models import DayWx, Deadline, Event, Forecast, HourWx
from ..render import MONTHS, WEEKDAYS
from . import b2
from .b2 import (AMBER, AMBER_SOFT, BLUE, BLUE_SOFT, CARD, INK, LINE, MU, PAGE, RED, RED_SOFT, TRACK,
                 icon3d, subject_3d, surface, weather_3d)
from .draw import PAD, W, Canvas, fit, font, glyph, width, wrap

SHORT_DAYS = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
ROW = 112
MAX_ROWS = 12

SUBJECT_ICONS = (
    ("physics", "atom"), ("biology", "leaf"), ("econom", "chart"), ("math", "calculator"),
    ("german", "translate"), ("eng", "book"), ("knowledge", "brain"), ("tok", "brain"),
    ("games", "ball"), ("core", "users"), ("pshe", "heart"),
)


def ru_day(day: date) -> str:
    return f"{WEEKDAYS[day.weekday()].lower()}, {day.day} {MONTHS[day.month - 1]}"


def deg(t: float) -> str:
    n = round(t)
    return f"+{n}" if n > 0 else str(n)


def _plural(n: int, one: str, few: str, many: str) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def _crop(c: Canvas, height: int) -> Canvas:
    img = c.img.crop((0, 0, W, height))
    return Canvas(img, ImageDraw.Draw(img), c.y)


def is_night(now: datetime) -> bool:
    return now.hour >= 17 or now.hour < 7


@dataclass(frozen=True)
class DayRow:
    start: datetime | None  # None: all day
    end: datetime | None
    title: str
    meta: str = ""
    kind: str = "lesson"  # lesson, free, event


def subject_icon(title: str) -> str:
    low = title.lower()
    return next((name for key, name in SUBJECT_ICONS if key in low), "cap")


def event_icon(title: str) -> str:
    low = title.lower()
    if any(w in low for w in ("train", "поезд", "lner", "→")):
        return "train"
    if any(w in low for w in ("deadline", "due", "сдать", "срок")):
        return "hourglass"
    return "star"


# --- the school day ------------------------------------------------------------------------------

ROW_H = 124


def day_card(day: date, rows: list[DayRow], now: datetime, *, week: str | None, sub: str,
             approximate: bool, wx: DayWx | None = None) -> bytes:
    c = b2.new(3400)
    kicker = f"{day.day} {MONTHS[day.month - 1]}" + (f", неделя {week}" if week else "")
    if day == now.date():
        kicker = "Сегодня, " + kicker
    night = day == now.date() and is_night(now) and now.hour >= 17
    icon = weather_3d(wx.code, night) if wx else "s_event"
    extra = f"{deg(wx.low)}…{deg(wx.high)}°" if wx else ""
    b2.header(c, kicker, WEEKDAYS[day.weekday()], sub, icon, extra=extra)

    allday = [r for r in rows if r.start is None]
    timed = sorted((r for r in rows if r.start is not None), key=lambda r: r.start)  # type: ignore[arg-type,return-value]
    for r in allday[:3]:
        chip = font("semi", 34)
        text = fit(r.title, chip, W - 2 * PAD - 110)
        surface(c, (PAD, c.y, PAD + width(text, chip) + 110, c.y + 76), 38)
        icon3d(c, subject_3d(r.title), PAD + 42, c.y + 38, 50)
        c.text((PAD + 80, c.y + 38), text, chip, BLUE, anchor="lm")
        c.y += 96
    shown = timed[:MAX_ROWS]
    if shown:
        top = c.y
        height = len(shown) * ROW_H + 32 + (70 if len(timed) > MAX_ROWS else 0)
        surface(c, (PAD - 24, top, W - PAD + 24, top + height))
        c.y = top + 16
        for n, r in enumerate(shown):
            _day_row(c, r, now, first=n == 0)
        if len(timed) > MAX_ROWS:
            c.text((PAD + 230, c.y + 14), f"и ещё {len(timed) - MAX_ROWS}", font("regular", 34), MU)
        c.y = top + height + 40
    elif not allday:
        surface(c, (PAD - 24, c.y, W - PAD + 24, c.y + 170))
        icon3d(c, "s_event", PAD + 50, c.y + 85, 90)
        c.text((PAD + 120, c.y + 85), "Ничего не запланировано", font("semi", 46), MU, anchor="lm")
        c.y += 210
    note = "Время уроков примерное" if approximate and any(r.kind != "event" for r in timed) else ""
    return b2.finish(c, c.y + (80 if note else 30), note)


def _day_row(c: Canvas, r: DayRow, now: datetime, first: bool) -> None:
    top = c.y
    mid = top + ROW_H // 2
    is_now = r.start is not None and r.end is not None and r.start <= now < r.end
    is_past = r.end is not None and r.end <= now
    if is_now:
        c.d.rounded_rectangle((PAD - 8, top + 4, W - PAD + 8, top + ROW_H - 4), 30, fill=BLUE_SOFT)
    elif not first:
        c.d.line((PAD + 230, top, W - PAD, top), fill=LINE, width=2)
    ink = MU if is_past else INK
    time_ink = BLUE if is_now else ink
    c.text((PAD + 8, mid - 6), r.start.strftime("%H:%M") if r.start else "", font("semi", 40), time_ink, anchor="ls")
    if r.end and r.kind != "event":
        c.text((PAD + 8, mid + 34), r.end.strftime("%H:%M"), font("regular", 30), MU, anchor="ls")
    cx = PAD + 178
    if r.kind == "free":
        c.d.ellipse((cx - 32, mid - 32, cx + 32, mid + 32), outline=TRACK, width=3)
        glyph(c.d, "coffee", (cx, mid), 34, MU)
    else:
        icon3d(c, subject_3d(r.title), cx, mid, 78, event_icon(r.title) if r.kind == "event" else subject_icon(r.title),
               fade=0.45 if is_past else 1.0)
    tx = cx + 62
    max_w = W - PAD - tx
    title = "Окно" if r.kind == "free" else r.title
    big = font("semi", 44)
    if r.meta:
        c.text((tx, mid - 4), fit(title, big, max_w), big, MU if r.kind == "free" else ink, anchor="ls")
        c.text((tx, mid + 36), fit(r.meta, font("regular", 30), max_w), font("regular", 30), MU, anchor="ls")
    else:
        c.text((tx, mid), fit(title, big, max_w), big, MU if r.kind == "free" else ink, anchor="lm")
    c.y += ROW_H


def lesson_rows(lessons: list, events: list[Event]) -> list[DayRow]:
    rows = [
        DayRow(l.start, l.end, l.subject or "Свободно",
               ", ".join(x for x in (l.period, l.room, l.teacher) if x), "free" if l.free else "lesson")
        for l in lessons
    ]
    for e in events:
        if isinstance(e.start, datetime):
            rows.append(DayRow(e.start, None, e.title, e.location, "event"))
        else:
            rows.append(DayRow(None, None, e.title, "", "event"))
    return rows



# --- weather -------------------------------------------------------------------------------------

WORDS = {0: "ясно", 1: "малооблачно", 2: "облачно, прояснения", 3: "пасмурно", 45: "туман", 48: "туман"}


def wx_word(code: int) -> str:
    if code in WORDS:
        return WORDS[code]
    if 51 <= code <= 57:
        return "морось"
    if 61 <= code <= 67 or 80 <= code <= 82:
        return "дождь"
    if 71 <= code <= 77 or code in (85, 86):
        return "снег"
    if code >= 95:
        return "гроза"
    return "облачно"


def rain_text(chance: int, snow: bool = False) -> str:
    """Chance of rain in words people use: «Сухо», «Дождь вряд ли, 20%», «Будет дождь, 70%»."""
    wet = "снег" if snow else "дождь"
    if chance < 15:
        return "Без осадков" if snow else "Сухо"
    if chance < 40:
        return f"{wet.capitalize()} вряд ли, {chance}%"
    if chance < 70:
        return f"Возможен {wet}, {chance}%"
    return f"Будет {wet}, {chance}%"



def weather_card(fc: Forecast, now: datetime) -> bytes:
    today = fc.days[0]
    c = b2.new(2600)
    now = now.astimezone(config.TZ)
    hours = [h for h in fc.hours if h.day == 0 and h.hour >= now.hour][:6]
    current = hours[0] if hours and hours[0].hour == now.hour else None
    code = current.code if current else today.code
    night = current.night if current else is_night(now)
    title = deg(current.temp) + "°" if current else f"{deg(today.low)}…{deg(today.high)}°"
    sub = f"{wx_word(code).capitalize()}, от {deg(today.low)} до {deg(today.high)}°"
    b2.header(c, f"{config.HOME_PLACE}, {ru_day(today.day)}", title, sub, weather_3d(code, night),
              title_size=170 if current else 120)
    _facts(c, today)
    if hours:
        _hour_tiles(c, hours, now.hour)
    rest = fc.days[1:5]
    if rest:
        _next_days(c, fc.days[: len(rest) + 1], rest)
    return b2.finish(c, c.y + 80, "Данные Open-Meteo")


def _facts(c: Canvas, today: DayWx) -> None:
    snow = wx_word(today.code) == "снег"
    facts = (("wind", f"Ветер до {round(today.wind_max)} км/ч"), ("drop", rain_text(today.rain, snow)))
    x = PAD - 24
    f = font("semi", 32)
    for name, text in facts:
        w = width(text, f) + 96
        surface(c, (x, c.y, x + w, c.y + 76), 38)
        glyph(c.d, name, (x + 40, c.y + 38), 34, BLUE)
        c.text((x + 70, c.y + 38), text, f, INK, anchor="lm")
        x += w + 16
    c.y += 112


def _hour_tiles(c: Canvas, hours: list[HourWx], current_hour: int) -> None:
    b2.section(c, "По часам")
    top = c.y
    surface(c, (PAD - 24, top, W - PAD + 24, top + 270))
    step = (W - 2 * PAD) / len(hours)
    for index, hour in enumerate(hours):
        x = int(PAD + (index + 0.5) * step)
        now = hour.hour == current_hour
        label = "Сейчас" if now else f"{hour.hour:02d}"
        c.text((x, top + 34), label, font("semi" if now else "medium", 30), INK if now else MU, anchor="ma")
        icon3d(c, weather_3d(hour.code, hour.night), x, top + 134, 86, "cloud")
        c.text((x, top + 186), deg(hour.temp) + "°", font("semi", 40), INK, anchor="ma")
        if hour.rain >= 20:
            c.text((x, top + 234), f"{hour.rain}%", font("semi", 27), BLUE, anchor="ma")
    c.y = top + 270 + 44


def _next_days(c: Canvas, span: tuple[DayWx, ...], rest: tuple[DayWx, ...]) -> None:
    """iOS-style rows: day, icon, rain chance and a bar from the night low to the day high."""
    b2.section(c, "Следующие дни")
    top = c.y
    row = 112
    surface(c, (PAD - 24, top, W - PAD + 24, top + row * len(rest) + 24))
    lo = min(d.low for d in span)
    hi = max(d.high for d in span)
    rng = max(1.0, hi - lo)
    bar_x0, bar_x1 = PAD + 520, W - PAD - 110
    for n, d in enumerate(rest):
        mid = top + 12 + row * n + row // 2
        if n:
            c.d.line((PAD, mid - row // 2, W - PAD, mid - row // 2), fill=LINE, width=2)
        c.text((PAD + 8, mid), "Завтра" if n == 0 else SHORT_DAYS[d.day.weekday()].capitalize(), font("semi", 38), INK, anchor="lm")
        icon3d(c, weather_3d(d.code), PAD + 270, mid, 70, "cloud")
        if d.rain >= 30:
            c.text((PAD + 320, mid), f"{d.rain}%", font("semi", 28), BLUE, anchor="lm")
        c.text((bar_x0 - 24, mid), deg(d.low) + "°", font("medium", 34), MU, anchor="rm")
        c.text((W - PAD, mid), deg(d.high) + "°", font("semi", 34), INK, anchor="rm")
        c.d.rounded_rectangle((bar_x0, mid - 6, bar_x1, mid + 6), 6, fill=TRACK)
        a = bar_x0 + int((d.low - lo) / rng * (bar_x1 - bar_x0))
        b = bar_x0 + int((d.high - lo) / rng * (bar_x1 - bar_x0))
        c.d.rounded_rectangle((a, mid - 6, max(a + 12, b), mid + 6), 6, fill=(255, 179, 64) if d.high >= 12 else (90, 200, 250))
    c.y = top + row * len(rest) + 24 + 40


# --- lists: deadlines and reminders --------------------------------------------------------------

def _chip(c: Canvas, x: int, top: int, big: str, small: str, tone: str) -> None:
    fill, ink = {"red": (RED_SOFT, RED), "amber": (AMBER_SOFT, AMBER), "blue": (BLUE_SOFT, BLUE)}.get(tone, (PAGE, INK))
    c.d.rounded_rectangle((x, top, x + 150, top + 110), 28, fill=fill)
    c.text((x + 75, top + 46), big, font("heavy", 44 if len(big) <= 3 else 34), ink, anchor="mm")
    if small:
        c.text((x + 75, top + 88), small, font("semi", 24), ink, anchor="mm")


def _list_card(c: Canvas, items: list[tuple[tuple[str, str, str], str, str, str]], more: int) -> None:
    """Rows in one white card: a coloured chip, the title, an icon and a grey line under it."""
    row = 158
    top = c.y
    surface(c, (PAD - 24, top, W - PAD + 24, top + row * len(items) + 24 + (60 if more else 0)))
    for n, ((big, small, tone), title, meta_icon, meta) in enumerate(items):
        y = top + 12 + n * row
        if n:
            c.d.line((PAD + 182, y, W - PAD, y), fill=LINE, width=2)
        _chip(c, PAD, y + 24, big, small, tone)
        tx = PAD + 182
        lines = wrap(title, font("semi", 40), W - PAD - tx, 2)
        ty = y + (34 if len(lines) == 1 else 18)
        for k, line in enumerate(lines):
            c.text((tx, ty + k * 48), line, font("semi", 40), INK)
        my = ty + len(lines) * 48 + 10
        glyph(c.d, meta_icon, (tx + 14, my + 17), 28, MU)
        c.text((tx + 40, my), meta, font("regular", 30), MU)
    if more:
        c.text((PAD + 182, top + 12 + len(items) * row + 6), f"и ещё {more}", font("regular", 32), MU)
    c.y = top + row * len(items) + 24 + (60 if more else 0) + 40


def deadlines_card(items: list[Deadline], today: date, art: str = "cloudy") -> bytes:
    c = b2.new(ROW_H * 14 + 900)
    if items:
        first = (items[0].due - today).days
        when = {0: "сегодня", 1: "завтра"}.get(first, f"через {first} {_plural(first, 'день', 'дня', 'дней')}")
        sub = f"{len(items)} {_plural(len(items), 'срок', 'срока', 'сроков')}, ближайший {when}"
    else:
        sub = "На две недели сроков нет, можно выдохнуть"
    b2.header(c, "На 14 дней вперёд", "Сроки", sub, "x_week")
    rows = []
    for d in items[:8]:
        left = (d.due - today).days
        if left <= 1:
            chip = ("!", "сегодня" if left == 0 else "завтра", "red")
        else:
            chip = (str(left), _plural(left, "день", "дня", "дней"), "amber" if left <= 3 else "")
        rows.append((chip, d.title, "calendar", ru_day(d.due)))
    if rows:
        _list_card(c, rows, max(0, len(items) - 8))
    return b2.finish(c, c.y + 80, "Из календаря: события со словами deadline, due, сдать")


def reminders_card(items: list[tuple[datetime, str]], now: datetime, art: str = "cloudy") -> bytes:
    c = b2.new(ROW_H * 14 + 900)
    sub = (f"{len(items)} {_plural(len(items), 'напоминание', 'напоминания', 'напоминаний')}" if items
           else "Пока ничего. Напиши «напомни в 18:00 …»")
    b2.header(c, "Бот напишет в нужное время", "Напоминания", sub, "x_tasks", title_size=92)
    today = now.date()
    rows = []
    for when, text in items[:8]:
        days = (when.date() - today).days
        label = {0: "сегодня", 1: "завтра"}.get(days, f"{SHORT_DAYS[when.weekday()]}, {when.day:02d}.{when.month:02d}")
        rows.append(((when.strftime("%H:%M"), label, "blue" if days == 0 else ""), text, "bell", ru_day(when.date())))
    if rows:
        _list_card(c, rows, max(0, len(items) - 8))
    return b2.finish(c, c.y + 80, "Убрать: «убери напоминание про …»")
