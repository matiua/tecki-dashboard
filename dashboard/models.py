"""Plain immutable data passed between sources, ranking and rendering."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime


@dataclass(frozen=True)
class MailItem:
    message_id: str
    sender: str  # already masked and shortened, not escaped
    subject: str  # already masked and shortened, not escaped
    snippet: str  # already masked and shortened, not escaped
    received: datetime
    labels: tuple[str, ...] = ()
    account: str = ""  # "school" or "personal": which mailbox it was read from (for "Открыть в Gmail")


@dataclass(frozen=True)
class MailDigest:
    school: tuple[MailItem, ...] = ()
    personal: tuple[MailItem, ...] = ()
    counts: tuple[tuple[str, int], ...] = ()  # personal labels counted, not listed: ("Orders", 2)


@dataclass(frozen=True)
class Event:
    title: str
    start: datetime | date
    all_day: bool = False
    location: str = ""
    source: str = ""
    url: str = ""

    @property
    def day(self) -> date:
        return self.start.date() if isinstance(self.start, datetime) else self.start


@dataclass(frozen=True)
class Weather:
    """Today in the home town, from Open-Meteo."""

    low: float
    high: float
    code: int  # WMO weather code of the day
    rain_hours: tuple[int, ...] = ()  # London hours (8-21) with a good chance of rain
    wind_max: float = 0.0  # km/h
    hours: tuple["HourWx", ...] = ()  # today and tomorrow, hour by hour


@dataclass(frozen=True)
class HourWx:
    hour: int  # London hour 0-23
    temp: float
    rain: int  # % chance
    code: int
    day: int = 0  # 0 today, 1 tomorrow
    night: bool = False


@dataclass(frozen=True)
class DayWx:
    day: date
    low: float
    high: float
    code: int
    rain: int  # highest hourly % chance of the day
    wind_max: float = 0.0


@dataclass(frozen=True)
class Forecast:
    """A few days ahead in the home town, plus today's hours."""

    days: tuple[DayWx, ...]
    hours: tuple[HourWx, ...] = ()  # today only


@dataclass(frozen=True)
class Lead:
    title: str
    detail: str = ""


@dataclass(frozen=True)
class LeadsResult:
    connected: bool
    leads: tuple[Lead, ...] = ()


@dataclass(frozen=True)
class Deadline:
    title: str
    due: date
    url: str = ""


@dataclass(frozen=True)
class Triage:
    brief: str
    today: tuple[str, ...] = ()
    week: tuple[str, ...] = ()
    priority: dict[str, str] = field(default_factory=dict)  # message_id -> priority

    def of(self, message_id: str) -> str:
        return self.priority.get(message_id, "fyi")


@dataclass(frozen=True)
class SummaryData:
    now: datetime
    mail: MailDigest | None = None
    events: tuple[Event, ...] | None = None
    leads: LeadsResult | None = None
    failed: tuple[str, ...] = field(default_factory=tuple)
    triage: Triage | None = None  # Claude's ranking; None means the rule-based summary
    ai_down: bool = False  # Claude is configured but could not be used this time
    weather: Weather | None = None
