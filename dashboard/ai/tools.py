"""Read-only tools the chat agent may call. None of them can change mail or the calendar."""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable

from .. import config
from ..classify import classify
from ..models import Event, MailItem

MAX_RESULTS = 15
MAX_DAYS = 60
MAX_QUERY = 200

TOOLS: list[dict[str, Any]] = [
    {
        "name": "search_mail",
        "description": (
            "Ищет письма в почте ученика и возвращает отправителя, тему, короткий отрывок (до 120 знаков) и дату. "
            "Тело письма недоступно. mailbox: school — школьный ящик, personal — личный Gmail, both — оба. "
            "query — поиск Gmail (from:, subject:, слова), пустая строка — все письма за период. "
            "days — за сколько последних дней искать (1-60)."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "mailbox": {"type": "string", "enum": ["school", "personal", "both"]},
                "query": {"type": "string"},
                "days": {"type": "integer"},
            },
            "required": ["mailbox", "query", "days"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_calendar",
        "description": "События из обоих календарей (личного и школьного) с сегодняшнего дня на days_ahead дней вперёд (0-30).",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"days_ahead": {"type": "integer"}},
            "required": ["days_ahead"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_lessons",
        "description": (
            "Школьное расписание ученика (недели A и B уже учтены, каникулы тоже): уроки P1-P6 с предметом, "
            "учителем, кабинетом и временем, свободные уроки, неделя A/B, ближайшие каникулы. "
            "С сегодняшнего дня на days_ahead дней вперёд (0-14). Используй для вопросов «что завтра», «когда физика», «есть ли окно»."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"days_ahead": {"type": "integer"}},
            "required": ["days_ahead"],
            "additionalProperties": False,
        },
    },
    {
        "name": "start_task",
        "description": (
            "Запускает большую задачу в фоне (несколько минут): глубокий разбор писем учителей за период с полным "
            "текстом, поиск и чтение файлов в школьном Google Drive, план подготовки, список по IA и т.п. "
            "Вызывай, только если ученик сам просит такую большую работу (план, разбор за месяц, всё по теме в Drive), "
            "а не для обычного вопроса. goal — задача своими словами, подробно. Результат появится в дашборде."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"goal": {"type": "string"}},
            "required": ["goal"],
            "additionalProperties": False,
        },
    },
    {
        "name": "set_reminder",
        "description": (
            "Ставит напоминание: в указанное время бот пришлёт ученику text. Вызывай, только если ученик сам просит "
            "напомнить или согласился на твоё предложение. when — время по Лондону «ГГГГ-ММ-ДД ЧЧ:ММ» (будущее, до 60 дней). "
            "Если время не названо («в пятницу»), выбери разумное (утро, 08:00) и скажи, на когда поставил."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"text": {"type": "string"}, "when": {"type": "string"}},
            "required": ["text", "when"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_reminders",
        "description": "Все поставленные напоминания с id и временем.",
        "strict": True,
        "input_schema": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
    },
    {
        "name": "cancel_reminder",
        "description": "Убирает напоминание по id из list_reminders. Только если ученик просит убрать.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"id": {"type": "string"}},
            "required": ["id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_weather",
        "description": (
            "Погода в " + config.HOME_PLACE + " (Open-Meteo): сегодня по часам (температура, шанс дождя) и по дням на days_ahead "
            "дней вперёд (0-6): минимум, максимум, шанс осадков, ветер."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"days_ahead": {"type": "integer"}},
            "required": ["days_ahead"],
            "additionalProperties": False,
        },
    },
    {
        "name": "remember",
        "description": (
            "Запоминает надолго. kind=done: ученик сказал, что что-то сделал («сделал», «зарегистрировался», «сдал») — "
            "запиши, что именно сделано, конкретно, с названием задачи. kind=fact: ученик рассказал о себе что-то "
            "надолго полезное (кружки, цели, предпочтения, как к нему обращаться) или попросил запомнить. "
            "Не записывай догадки и содержимое писем."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"kind": {"type": "string", "enum": ["fact", "done"]}, "text": {"type": "string"}},
            "required": ["kind", "text"],
            "additionalProperties": False,
        },
    },
    {
        "name": "forget_note",
        "description": "Убирает запомненное по id (из блоков facts/done). Только если ученик просит забыть или факт устарел по его словам.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"id": {"type": "string"}},
            "required": ["id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "today_overview",
        "description": "Сегодняшняя сводка: школьные письма за сутки по видам, важные личные письма, дедлайны и события. Удобно для общих вопросов про сегодня.",
        "strict": True,
        "input_schema": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
    },
]


@dataclass(frozen=True)
class ToolBox:
    """What the tools run against. Real sources in production, fakes in tests."""

    search: Callable[[str, str, int], list[tuple[str, MailItem]]]  # (box, query, days) -> [(box, item)]
    calendar: Callable[[int], tuple[Event, ...]]
    overview: Callable[[], dict[str, Any]]
    now: Callable[[], datetime]
    start_task: Callable[[str], str] | None = None  # goal -> status text; None where tasks can't start
    reminders: Any | None = None  # my_reminders.Reminders; None where reminders can't be set
    notes: Any | None = None  # memory.Notes; None where nothing is remembered
    forecast: Callable[[int], Any] | None = None  # days -> models.Forecast


def _clamp(value: Any, low: int, high: int, default: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


def clean_query(query: Any) -> str:
    text = re.sub(r"\s+", " ", str(query or "")).strip()[:MAX_QUERY]
    return text


def gmail_query(query: str, days: int) -> str:
    base = f"newer_than:{days}d -label:{config.SKIP_LABEL}"
    return f"({query}) {base}" if query else base


def _mail_row(box: str, item: MailItem) -> dict[str, Any]:
    sorted_mail = classify(item)
    return {
        "id": item.message_id,
        "mailbox": box,
        "kind": sorted_mail.kind,
        "course": sorted_mail.course,
        "from": item.sender,
        "subject": item.subject,
        "snippet": item.snippet,
        "date": item.received.astimezone(config.TZ).strftime("%d.%m.%Y %H:%M"),
    }


def _event_row(e: Event) -> dict[str, Any]:
    clock = e.start.strftime("%H:%M") if isinstance(e.start, datetime) else "весь день"
    return {"title": e.title, "date": e.day.strftime("%a %d.%m.%Y"), "time": clock}


def run_tool(name: str, args: dict[str, Any], box: ToolBox) -> str:
    """Returns JSON text for the tool_result. Raises ValueError for an unknown tool."""
    if name == "search_mail":
        mailbox = args.get("mailbox") if args.get("mailbox") in ("school", "personal", "both") else "both"
        days = _clamp(args.get("days"), 1, MAX_DAYS, 7)
        found = box.search(mailbox, clean_query(args.get("query")), days)
        rows = [_mail_row(b, m) for b, m in found[:MAX_RESULTS * 2]]
        return json.dumps({"count": len(rows), "mail": rows}, ensure_ascii=False)
    if name == "get_calendar":
        days = _clamp(args.get("days_ahead"), 0, 30, 7)
        today = box.now().astimezone(config.TZ).date()
        events = [e for e in box.calendar(days) if today <= e.day <= today + timedelta(days=days)]
        return json.dumps({"events": [_event_row(e) for e in events]}, ensure_ascii=False)
    if name == "today_overview":
        return json.dumps(box.overview(), ensure_ascii=False)
    if name == "get_lessons":
        return json.dumps(lessons_rows(box.now(), _clamp(args.get("days_ahead"), 0, 14, 1)), ensure_ascii=False)
    if name in REMINDER_TOOLS:
        return _reminder_tool(name, args, box)
    if name in NOTE_TOOLS:
        return _note_tool(name, args, box)
    if name == "get_weather":
        return _weather_tool(_clamp(args.get("days_ahead"), 0, 6, 1), box)
    if name == "start_task":
        if box.start_task is None:
            return "Большие задачи здесь недоступны."
        return box.start_task(str(args.get("goal", "")))
    raise ValueError(f"unknown tool {name}")


REMINDER_TOOLS = ("set_reminder", "list_reminders", "cancel_reminder")
NOTE_TOOLS = ("remember", "forget_note")
CHAT_ONLY_TOOLS = REMINDER_TOOLS + NOTE_TOOLS + ("start_task",)


def _weather_tool(days: int, box: ToolBox) -> str:
    if box.forecast is None:
        return "Погода здесь недоступна."
    fc = box.forecast(days + 1)
    return json.dumps({
        "place": config.HOME_PLACE,
        "today_hours": [{"hour": h.hour, "temp": round(h.temp, 1), "rain_chance": h.rain} for h in fc.hours if 7 <= h.hour <= 22],
        "days": [{"date": d.day.strftime("%a %d.%m.%Y"), "low": round(d.low), "high": round(d.high),
                  "rain_chance": d.rain, "wind_max_kmh": round(d.wind_max), "wmo_code": d.code} for d in fc.days[:days + 1]],
    }, ensure_ascii=False)


def _note_tool(name: str, args: dict[str, Any], box: ToolBox) -> str:
    from .memory import NoteError

    if box.notes is None:
        return "Память здесь недоступна."
    if name == "forget_note":
        gone = box.notes.remove(str(args.get("id", "")))
        return f"Забыл: {gone.text}" if gone else "Такой заметки нет."
    try:
        note = box.notes.add(str(args.get("kind", "")), str(args.get("text", "")), box.now())
    except NoteError as exc:
        return f"Не записано: {exc}"
    return f"Записано ({note.kind}, id {note.id}): {note.text}"


def lessons_rows(now: datetime, days: int) -> dict[str, Any]:
    from .. import school

    today = now.astimezone(config.TZ).date()
    out = []
    for i in range(days + 1):
        day = today + timedelta(days=i)
        rows = [
            {"period": l.period, "time": f"{l.start:%H:%M}-{l.end:%H:%M}",
             **({"free": True} if l.free else {"subject": l.subject, "teacher": l.teacher, "room": l.room})}
            for l in school.lessons(day)
        ]
        out.append({"date": day.strftime("%a %d.%m.%Y"), "week": school.week_letter(day),
                    "school_day": school.is_school_day(day), "lessons": rows})
    brk = school.next_break(today)
    return {
        "days": out,
        "times_approximate": not school.PERIOD_TIMES_CONFIRMED,
        "next_break": {"kind": brk[0], "starts": brk[1].strftime("%a %d.%m.%Y")} if brk else None,
    }


def _reminder_tool(name: str, args: dict[str, Any], box: ToolBox) -> str:
    from ..my_reminders import ReminderError, human_when, parse_when

    if box.reminders is None:
        return "Напоминания здесь недоступны."
    now = box.now()
    if name == "list_reminders":
        rows = [{"id": r.id, "when": human_when(r.when, now), "text": r.text} for r in box.reminders.all()]
        return json.dumps({"reminders": rows}, ensure_ascii=False)
    if name == "cancel_reminder":
        gone = box.reminders.cancel(str(args.get("id", "")))
        return f"Убрано: {gone.text}" if gone else "Такого напоминания нет. Посмотри list_reminders."
    try:
        r = box.reminders.add(str(args.get("text", "")), parse_when(str(args.get("when", "")), now))
    except ReminderError as exc:
        return f"Не поставлено: {exc}"
    return f"Поставлено на {human_when(r.when, now)}: {r.text}"


def default_toolbox(now: Callable[[], datetime]) -> ToolBox:
    from ..payload import to_payload
    from ..sources.calendar import CalendarSource
    from ..sources.gmail import GmailSource, to_mail_item
    from ..sources.google import default_client
    from ..summary import collect, default_specs

    def search(mailbox: str, query: str, days: int) -> list[tuple[str, MailItem]]:
        boxes = ["school", "personal"] if mailbox == "both" else [mailbox]
        q = gmail_query(query, days)

        def one(name: str) -> list[tuple[str, MailItem]]:
            source = GmailSource(default_client(name))
            labels = source._labels()
            skip = {lid for lid, n in labels.items() if n == config.SKIP_LABEL}
            ids = source._list(q)[:MAX_RESULTS]
            with ThreadPoolExecutor(max_workers=8) as pool:
                raw = list(pool.map(source._get, ids))
            return [(name, to_mail_item(m, labels)) for m in raw if not skip.intersection(m.get("labelIds", []))]

        out: list[tuple[str, MailItem]] = []
        with ThreadPoolExecutor(max_workers=2) as pool:
            for part in pool.map(one, boxes):
                out += part
        return sorted(out, key=lambda pair: pair[1].received, reverse=True)

    def calendar(days: int) -> tuple[Event, ...]:
        events: list[Event] = []
        for account, ids in (("personal", None), ("school", ("primary",))):
            events += CalendarSource(default_client(account), ids=ids).fetch(now(), days=days)
        from ..school import SchoolDatesSource

        events += SchoolDatesSource().fetch(now(), days=days)
        unique = {(e.title, e.start): e for e in events}
        return tuple(sorted(unique.values(), key=lambda e: (e.day, _event_row(e)["time"])))

    def overview() -> dict[str, Any]:
        data = to_payload(collect(default_specs(), now()))
        data.pop("stats", None)
        return data

    def forecast(days: int) -> Any:
        from ..sources.weather import WeatherSource

        return WeatherSource().forecast(now(), days)

    return ToolBox(search=search, calendar=calendar, overview=overview, now=now, forecast=forecast)
