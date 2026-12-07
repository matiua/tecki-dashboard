"""Morning send: once per London day, at or after 06:50.

Vercel Cron runs in UTC, so it calls at 05:50 and 06:50 UTC. In winter the
first call is too early and skipped; in summer (BST) the second call finds
the day already claimed. The claim is an atomic SET NX in Redis.
"""
from __future__ import annotations

from datetime import datetime
from typing import Callable

from . import config
from .store import Store

CLAIM_TTL_SECONDS = 2 * 24 * 3600


def is_send_time(now: datetime) -> bool:
    local = now.astimezone(config.TZ)
    return (local.hour, local.minute) >= (config.SEND_HOUR, config.SEND_MINUTE)


def day_key(now: datetime) -> str:
    return f"sent:{now.astimezone(config.TZ).date().isoformat()}"


def run_scheduled(
    store: Store,
    build: Callable[[datetime], str],
    send: Callable[[str], None],
    now: datetime,
) -> str:
    if not is_send_time(now):
        return "too-early"
    key = day_key(now)
    if not store.set_nx(key, now.isoformat(), CLAIM_TTL_SECONDS):
        return "already-sent"
    try:
        send(build(now))
    except Exception:
        store.delete(key)  # let the next cron call retry today
        raise
    return "sent"
