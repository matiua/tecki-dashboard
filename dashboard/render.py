"""Builds the Russian message in Telegram HTML. Every dynamic value is escaped."""
from __future__ import annotations

from datetime import date, timedelta

from . import config
from .classify import ANNOUNCEMENT, ASSIGNMENT, KIND_TITLES, LETTER, SHARED, SortedMail, group
from .models import Deadline, MailItem, SummaryData
from .rank import deadlines, today_actions
from .links import button, classroom_url, gmail_url, short
from .sanitize import esc
from .sources.weather import weather_line
from .trips import Trip, trips_between
from . import school

TELEGRAM_LIMIT = 4096
GROUP_SHOWN = 15  # per kind, the rest is a count
DEADLINES_SHOWN = 12
MAIN_SHOWN = 3  # the rest of today's list goes into the folded part
LETTER_BUTTONS = 2

WEEKDAYS = ("Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье")
MONTHS = (
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
)
NO_DATA = "<i>нет данных</i>"


def human_date(day: date) -> str:
    return f"{WEEKDAYS[day.weekday()]}, {day.day} {MONTHS[day.month - 1]}"


def _when(due: date, today: date) -> str:
    delta = (due - today).days
    if delta < 0:
        return f"⚠️ просрочено на {-delta} {plural(delta, 'день', 'дня', 'дней')}"
    if delta == 0:
        return "сегодня"
    if delta == 1:
        return "завтра"
    return f"{due.strftime('%d.%m')}, через {delta} {plural(delta, 'день', 'дня', 'дней')}"


def plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(n)
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def _section(icon: str, title: str, lines: list[str], note: str = "") -> str:
    head = f"{icon} <b>{title}</b>" + (f", <i>{note}</i>" if note else "")
    return head + "\n" + "\n".join(lines)


def _bullets(items: list[str], empty: str) -> list[str]:
    return [f"• {line}" for line in items] if items else [f"<i>{empty}</i>"]


def _capped(lines: list[str]) -> list[str]:
    if len(lines) > GROUP_SHOWN:
        return lines[:GROUP_SHOWN] + [f"<i>и ещё {len(lines) - GROUP_SHOWN}</i>"]
    return lines


def _deadline_line(d: Deadline, today: date) -> str:
    return f"• {esc(d.title)}: {_when(d.due, today)}"


MARKS = {"urgent": "❗ ", "soon": "⏰ "}
PRIORITY_ORDER = {"urgent": 0, "soon": 1, "fyi": 2, "noise": 3}


def _school_line(m: SortedMail, mark: str = "") -> str:
    return _school_line_body(m).replace("• ", "• " + mark, 1)


def _school_line_body(m: SortedMail) -> str:
    if m.kind in (ASSIGNMENT, ANNOUNCEMENT):
        meta = ", ".join(esc(x) for x in (m.course, m.who) if x)
        return f"• <b>{esc(m.title)}</b>" + (f", <i>{meta}</i>" if meta else "")
    if m.kind == SHARED:
        return f"• {esc(m.who)}: <b>{esc(m.title)}</b>"
    line = f"• <b>{esc(m.who)}</b>: {esc(m.title)}"
    if m.item.snippet and m.kind == LETTER:
        line += f"\n  <i>{esc(m.item.snippet)}</i>"
    return line


def _mail_line(m: MailItem) -> str:
    line = f"• <b>{esc(m.sender)}</b>: {esc(m.subject)}"
    return line + (f"\n  <i>{esc(m.snippet)}</i>" if m.snippet else "")


def _school(data: SummaryData) -> list[str]:
    if data.mail is None:
        return [_section("🏫", "Школа", [NO_DATA])]
    items = data.mail.school
    if not items:
        return [_section("🏫", "Школа", ["<i>за сутки писем нет</i>"])]
    blocks = []
    triage = data.triage
    for kind, mails in group(items).items():
        icon, title = KIND_TITLES[kind]
        if triage is None:
            lines = [_school_line(m) for m in mails]
        else:
            ranked = sorted(mails, key=lambda m: PRIORITY_ORDER[triage.of(m.item.message_id)])
            shown = [m for m in ranked if triage.of(m.item.message_id) != "noise"]
            lines = [_school_line(m, MARKS.get(triage.of(m.item.message_id), "")) for m in shown]
            hidden = len(mails) - len(shown)
            if hidden:
                lines.append(f"<i>ещё {hidden} неважн{'ое' if hidden == 1 else 'ых'} скрыто</i>")
        blocks.append(f"{icon} <b>{title}</b>, {len(mails)}\n" + "\n".join(_capped(lines)))
    return blocks


def _counts_line(counts: tuple[tuple[str, int], ...]) -> str:
    return ", ".join(f"{config.COUNTED_LABELS.get(name, name)} {n}" for name, n in counts)


def _personal(data: SummaryData) -> str:
    if data.mail is None:
        return _section("🏠", "Личная почта", [NO_DATA])
    counts = _counts_line(data.mail.counts)
    items = data.mail.personal
    if not items:
        line = "<i>важных писем нет</i>" + (f", {counts}" if counts else "")
        return _section("🏠", "Личная почта", [line])
    marks = data.triage
    lines = _capped([
        _mail_line(m).replace("• ", "• " + (MARKS.get(marks.of(m.message_id), "") if marks else ""), 1)
        for m in items
    ])
    if counts:
        lines.append(f"<i>{counts}</i>")
    return _section("🏠", "Личная почта", lines, note="Urgent и Family")


def _deadlines(data: SummaryData, today: date) -> str:
    if data.events is None:
        return _section("⏳", "Дедлайны", [NO_DATA])
    dls = deadlines(data.events, today)
    lines = [_deadline_line(d, today) for d in dls[:DEADLINES_SHOWN]] or ["<i>на 14 дней дедлайнов нет</i>"]
    if len(dls) > DEADLINES_SHOWN:
        lines.append(f"<i>и ещё {len(dls) - DEADLINES_SHOWN}</i>")
    return _section("⏳", "Дедлайны", lines)


def _overview(data: SummaryData, today: date) -> str:
    """The rule-based retelling when there is no AI brief: plain counts in one sentence."""
    parts = []
    if data.mail is not None:
        n = len(data.mail.school)
        parts.append(f"{n} {plural(n, 'письмо', 'письма', 'писем')} из школы")
        if data.mail.personal:
            parts.append(f"важных личных {len(data.mail.personal)}")
    if data.events is not None:
        n = sum(1 for e in data.events if e.day == today)
        parts.append(f"{n} {plural(n, 'событие', 'события', 'событий')} сегодня" if n else "событий сегодня нет")
    return (", ".join(parts) + ".").capitalize() if parts else ""


def _leads(data: SummaryData) -> str | None:
    if data.leads is None:
        return f"💼 <b>Лиды</b>: {NO_DATA}"
    if not data.leads.connected:
        return None  # nothing to say every morning
    leads = [f"• {esc(l.title)}" + (f": {esc(l.detail)}" if l.detail else "") for l in data.leads.leads]
    return _section("💼", "Лиды", leads or ["<i>новых лидов нет</i>"])


def next_trip(data: SummaryData, today: date) -> Trip | None:
    """A train today or tomorrow, the earliest one."""
    found = trips_between(data.events, today, today + timedelta(days=1))
    return min(found, key=lambda t: t.departs) if found else None


def _trip_line(trip: Trip, today: date) -> str:
    clock = trip.departs.astimezone(config.TZ).strftime("%H:%M")
    day = "Сегодня" if trip.departs.astimezone(config.TZ).date() == today else "Завтра"
    return f"🚆 {day} поезд в {clock}, {esc(trip.title)}"


def _clock(when) -> str:
    return ("" if school.PERIOD_TIMES_CONFIRMED else "≈") + when.strftime("%H:%M")


def school_line(today: date) -> str | None:
    """'🏫 Неделя A, 5 уроков, первый Physics HL в ≈08:45, до каникул 8 дн.' or the holiday note."""
    lessons = [l for l in school.lessons(today) if not l.free]
    if lessons:
        n = len(lessons)
        line = f"🏫 Неделя {school.week_letter(today)}, {n} {plural(n, 'урок', 'урока', 'уроков')}, " \
               f"первый {lessons[0].subject} в {_clock(lessons[0].start)}"
        brk = school.next_break(today)
        if brk and (brk[1] - today).days <= 14:
            days = (brk[1] - today).days
            line += f", до каникул {days} {plural(days, 'день', 'дня', 'дней')}"
        return esc(line)
    back = school.back_to_school(today)
    if today.weekday() < 5 and back and (back - today).days > 3:
        return esc(f"🏖 Каникулы, уроки снова с {WEEKDAYS[back.weekday()].lower()}, {back.day} {MONTHS[back.month - 1]}")
    return None


def _lessons_block(today: date) -> str | None:
    rows = school.lessons(today)
    if not rows:
        return None
    lines = []
    for l in rows:
        what = "свободно" if l.free else f"<b>{esc(l.subject)}</b>, {esc(', '.join(x for x in (l.teacher, l.room) if x))}"
        lines.append(f"• {_clock(l.start)} {l.period} {what}")
    return _section("🏫", f"Уроки, неделя {school.week_letter(today)}", lines)


def _head(data: SummaryData, today: date) -> str:
    lines = [f"<b>{human_date(today)}</b>"]
    if data.weather is not None:
        lines.append(esc(weather_line(data.weather)))
    lesson_line = school_line(today)
    if lesson_line:
        lines.append(lesson_line)
    trip = next_trip(data, today)
    if trip is not None:
        lines.append(_trip_line(trip, today))
    return "\n".join(lines)


def _main(data: SummaryData) -> str:
    if data.triage is not None:
        actions = [esc(a) for a in data.triage.today]
    else:
        actions = [esc(a) for a in today_actions(data)]
    if not actions and data.mail is None and data.events is None:
        return "<b>Главное</b>\n" + NO_DATA
    shown = _bullets(actions[:MAIN_SHOWN], "ничего срочного")
    return "<b>Главное</b>\n" + "\n".join(shown)


def _details(data: SummaryData, today: date) -> list[str]:
    """Everything below the top, in reading order. Each block is balanced HTML without blockquotes."""
    out: list[str] = []
    rest = list(data.triage.today[MAIN_SHOWN:]) if data.triage else []
    if rest:
        out.append(_section("🎯", "Ещё сегодня", _bullets([esc(a) for a in rest], "")))
    if data.triage and data.triage.week:
        out.append(_section("📌", "На этой неделе", _bullets([esc(a) for a in data.triage.week], "")))
    lessons = _lessons_block(today)
    if lessons:
        out.append(lessons)
    out.append(_deadlines(data, today))
    out += _school(data)
    out.append(_personal(data))
    leads = _leads(data)
    if leads:
        out.append(leads)
    if data.ai_down:
        out.append("<i>Сегодня разобрал по простым правилам, без умного пересказа.</i>")
    return out


def _fold(blocks: list[str], budget: int) -> str:
    """One expandable quote, cut on line boundaries so the whole message fits one Telegram message."""
    open_tag, close_tag = "<blockquote expandable>", "</blockquote>"
    more = "\n<i>Остальное в дашборде.</i>"
    lines = "\n\n".join(blocks).split("\n")
    room = budget - len(open_tag) - len(close_tag)
    kept: list[str] = []
    used = 0
    for i, line in enumerate(lines):
        cost = len(line) + 1
        if used + cost > room - (len(more) if i < len(lines) - 1 else 0):
            kept.append(more.strip())
            break
        kept.append(line)
        used += cost
    return open_tag + "\n".join(kept).strip() + close_tag


def render(data: SummaryData) -> str:
    """Date, weather and train on top, the retelling and up to three main things, the rest folded."""
    today = data.now.astimezone(config.TZ).date()
    top = [_head(data, today)]
    brief = data.triage.brief if data.triage and data.triage.brief else _overview(data, today)
    if brief:
        top.append(f"<i>{esc(brief)}</i>")
    top.append(_main(data))
    tail = ["⚠️ Не открылось: " + esc(", ".join(data.failed))] if data.failed else []
    used = sum(len(b) + 2 for b in top + tail)
    return "\n\n".join(top + [_fold(_details(data, today), TELEGRAM_LIMIT - used - 2)] + tail)


def summary_buttons(data: SummaryData) -> list[list[dict[str, str]]]:
    """Buttons under the morning message: the urgent letters, Classroom's to-do, the train board."""
    today = data.now.astimezone(config.TZ).date()
    rows: list[list[dict[str, str]]] = []
    if data.mail is not None and data.triage is not None:
        mail = [m for m in data.mail.school + data.mail.personal if data.triage.of(m.message_id) == "urgent"]
        for m in mail[:LETTER_BUTTONS]:
            url = gmail_url(m.account or "school", m.message_id)
            if url:
                rows.append([button("✉️ " + short(m.subject or m.sender), url)])
    trip = next_trip(data, today)
    bottom = [button("📚 Classroom: что сдать", classroom_url())]
    if trip is not None:
        bottom.append(button("🚆 Табло поездов", trip.board_url))
    rows.append(bottom)
    return rows


def split_message(text: str, limit: int = TELEGRAM_LIMIT) -> list[str]:
    """Split on section and line boundaries so HTML tags are never cut."""
    chunks: list[str] = []
    current = ""
    for block in text.split("\n\n"):
        for piece in _fit(block, limit):
            candidate = f"{current}\n\n{piece}" if current else piece
            if len(candidate) <= limit:
                current = candidate
            else:
                chunks.append(current)
                current = piece
    if current:
        chunks.append(current)
    return chunks


def _fit(block: str, limit: int) -> list[str]:
    if len(block) <= limit:
        return [block]
    parts, current = [], ""
    for line in block.split("\n"):
        line = line[:limit]
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) <= limit:
            current = candidate
        else:
            parts.append(current)
            current = line
    if current:
        parts.append(current)
    return parts
