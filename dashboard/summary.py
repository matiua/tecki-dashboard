"""Collects every source independently: one failure never blocks the others."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Callable

from .models import Event, MailDigest, SummaryData, Weather
from .render import render, summary_buttons
from .sources.calendar import CalendarSource
from .sources.gmail import GmailSource, SchoolInboxSource, merge_digests
from . import config
from .sources.classroom import ClassroomSource, TOKEN
from .sources.google import GoogleClient, default_client
from .sources.leads import NotConnectedLeadSource
from .sources.weather import WeatherSource
from .school import SchoolDatesSource

log = logging.getLogger("dashboard")


@dataclass(frozen=True)
class SourceSpec:
    name: str
    field: str  # SummaryData field to fill
    fetch: Callable[[datetime], Any]


def _lazy(build: Callable[[], Any]) -> Callable[[datetime], Any]:
    """Build the source inside the worker, so missing secrets count as that source failing."""
    return lambda now: build().fetch(now)


def default_specs() -> list[SourceSpec]:
    specs = [
        SourceSpec("Gmail", "mail", _lazy(lambda: GmailSource(default_client()))),
        SourceSpec("Gmail (школа)", "mail", _lazy(lambda: SchoolInboxSource(default_client("school")))),
        SourceSpec("Google Calendar", "events", _lazy(lambda: CalendarSource(default_client()))),
        SourceSpec(
            "Google Calendar (школа)",
            "events",
            _lazy(lambda: CalendarSource(default_client("school"), ids=("primary",))),
        ),
        SourceSpec("MapLift", "leads", _lazy(NotConnectedLeadSource)),
        SourceSpec("Погода", "weather", _lazy(WeatherSource)),
        SourceSpec("Школа: даты", "events", _lazy(SchoolDatesSource)),
    ]

    token = config.get_secret(TOKEN, required=False)
    if token:
        specs.append(SourceSpec("Google Classroom", "events", _lazy(lambda: ClassroomSource(GoogleClient(
            config.get_secret("GOOGLE_CLIENT_ID"), config.get_secret("GOOGLE_CLIENT_SECRET"), token,
        )))))
    return specs


def collect(specs: list[SourceSpec], now: datetime) -> SummaryData:
    results: dict[str, Any] = {}
    failed: list[str] = []
    with ThreadPoolExecutor(max_workers=len(specs) or 1) as pool:
        futures = [(spec, pool.submit(spec.fetch, now)) for spec in specs]
        for spec, future in futures:
            try:
                results[spec.field] = _merge(results.get(spec.field), future.result())
            except Exception as exc:  # noqa: BLE001 - any source error is reported, not raised
                log.warning("source failed: %s (%s)", spec.name, type(exc).__name__)
                failed.append(spec.name)
    mail = results.get("mail")
    weather = results.get("weather")
    return SummaryData(
        now=now,
        mail=mail if isinstance(mail, MailDigest) else None,
        events=results.get("events"),
        leads=results.get("leads"),
        failed=tuple(failed),
        weather=weather if isinstance(weather, Weather) else None,
    )


def _merge(old: Any, new: Any) -> Any:
    """Several sources can fill one field (two mailboxes, two calendars)."""
    if old is None:
        return new
    if isinstance(old, MailDigest) and isinstance(new, MailDigest):
        return merge_digests(old, new)
    if isinstance(old, tuple) and isinstance(new, tuple):
        unique = {(e.title, e.start): e for e in old + new}  # shared invites appear in both
        return tuple(sorted(unique.values(), key=_event_key))
    return new


def _event_key(event: Event) -> tuple:
    clock = event.start.strftime("%H:%M") if hasattr(event.start, "hour") else "00:00"
    return (event.day, clock)


def add_triage(data: SummaryData, ai_client: Any | None, done: tuple[str, ...] = ()) -> SummaryData:
    """Claude's ranking when a key is configured; on any failure keep the rule-based summary.

    `done` is what the student already marked as done, so the ranking doesn't suggest it again.
    """
    if ai_client is None:
        return data
    from .ai.client import AiUnavailable
    from .ai.triage import triage

    try:
        return replace(data, triage=triage(data, ai_client, done))
    except AiUnavailable:
        return replace(data, ai_down=True)


@dataclass(frozen=True)
class Message:
    """The morning summary: Telegram HTML and the URL buttons under it."""

    html: str
    buttons: list[list[dict[str, str]]]


def build_message(specs: list[SourceSpec], now: datetime, ai_client: Any | None = None,
                  done: tuple[str, ...] = ()) -> Message:
    data = add_triage(collect(specs, now), ai_client, done)
    return Message(render(data), summary_buttons(data))
