from datetime import datetime, timezone

import pytest

from dashboard.scheduler import day_key, is_send_time, run_scheduled
from dashboard.store import MemoryStore


def utc(*args):
    return datetime(*args, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "when, expected",
    [
        (utc(2026, 12, 4, 5, 50), False),  # winter: 05:50 London
        (utc(2026, 12, 4, 6, 50), True),   # winter: 06:50 London
        (utc(2026, 7, 4, 5, 50), True),    # summer: 06:50 BST
        (utc(2026, 7, 4, 5, 49), False),
    ],
)
def test_send_time_follows_london(when, expected):
    assert is_send_time(when) is expected


def test_once_per_day():
    store, sent = MemoryStore(), []
    run = lambda at: run_scheduled(store, lambda _: "msg", sent.append, at)  # noqa: E731
    assert run(utc(2026, 7, 4, 5, 50)) == "sent"
    assert run(utc(2026, 7, 4, 6, 50)) == "already-sent"
    assert run(utc(2026, 7, 5, 5, 50)) == "sent"
    assert sent == ["msg", "msg"]


def test_too_early_does_not_claim():
    store = MemoryStore()
    assert run_scheduled(store, lambda _: "m", lambda _: None, utc(2026, 12, 4, 5, 50)) == "too-early"
    assert store.data == {}


def test_failed_send_releases_day():
    store = MemoryStore()

    def boom(_):
        raise ConnectionError

    with pytest.raises(ConnectionError):
        run_scheduled(store, lambda _: "m", boom, utc(2026, 12, 4, 6, 50))
    assert day_key(utc(2026, 12, 4, 6, 50)) not in store.data
    assert run_scheduled(store, lambda _: "m", lambda _: None, utc(2026, 12, 4, 7, 0)) == "sent"
