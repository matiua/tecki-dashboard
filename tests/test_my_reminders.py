from datetime import datetime, timedelta

import pytest

from dashboard import config
from dashboard.links import gmail_url, take_markers
from dashboard.models import Event
from dashboard.my_reminders import ReminderError, Reminders, list_text, parse_when, run_tick
from dashboard.store import MemoryStore


def test_parse_when_is_london_time_and_future(now):
    assert parse_when("2026-12-04 18:00", now) == datetime(2026, 12, 4, 18, 0, tzinfo=config.TZ)
    for bad in ("2026-12-04 06:00", "завтра", "2027-06-01 08:00"):
        with pytest.raises(ReminderError):
            parse_when(bad, now)


def test_due_reminders_are_sent_once_and_removed(now):
    store = MemoryStore()
    r = Reminders(store)
    r.add("доделать IA", now + timedelta(minutes=10))
    r.add("consent form", now + timedelta(days=1))
    sent = []
    send = lambda text, rows: sent.append((text, rows))  # noqa: E731
    assert run_tick(store, send, now) == "sent:0 trips:0"
    run_tick(store, send, now + timedelta(minutes=12))
    run_tick(store, send, now + timedelta(minutes=17))
    assert sent == [("⏰ доделать IA", [])]
    assert [x.text for x in r.all()] == ["consent form"]


def test_failed_send_is_retried(now):
    store = MemoryStore()
    Reminders(store).add("x", now + timedelta(minutes=1))

    def broken(text, rows):
        raise RuntimeError("telegram down")

    run_tick(store, broken, now + timedelta(minutes=2))
    assert len(Reminders(store).all()) == 1


def test_reminder_text_is_escaped_and_limited(now):
    store = MemoryStore()
    r = Reminders(store)
    r.add("<b>x</b>", now + timedelta(hours=1))
    assert "&lt;b&gt;" in list_text(r.all(), now)
    for _ in range(29):
        r.add("y", now + timedelta(hours=2))
    with pytest.raises(ReminderError):
        r.add("one too many", now + timedelta(hours=3))


def test_trains_get_evening_and_hour_before_reminders_once(now):
    store = MemoryStore()
    train = Event("Train to London Kings Cross", datetime(2026, 12, 5, 7, 47, tzinfo=config.TZ))
    sent = []
    run_tick(store, lambda t, rows: sent.append((t, rows)), now, events=lambda: (train,))
    run_tick(store, lambda t, rows: sent.append((t, rows)), now, events=lambda: (train,))  # scanned once an hour
    times = [x.when for x in Reminders(store).all()]
    assert times == [datetime(2026, 12, 4, 20, 0, tzinfo=config.TZ), datetime(2026, 12, 5, 6, 47, tzinfo=config.TZ)]
    store.delete("trip-scan")
    run_tick(store, lambda t, rows: None, now, events=lambda: (train,))
    assert len(Reminders(store).all()) == 2  # not added twice
    run_tick(store, lambda t, rows: sent.append((t, rows)), datetime(2026, 12, 5, 6, 50, tzinfo=config.TZ))
    assert len(sent) == 2 and "07:47" in sent[1][0]
    assert sent[1][1][0][0]["url"].endswith("/YRK/KGX/")


def test_markers_become_buttons_and_bad_ids_are_dropped():
    text, rows = take_markers("Ответ.\n[[mail:school:18c2f0a1b2c3d4e5|Physics IA]]\n[[mail:school:../evil|x]] [[classroom|Что сдать]]")
    assert text.startswith("Ответ.") and "[[mail:school:18c2" not in text
    urls = [r[0]["url"] for r in rows]
    assert urls[0] == gmail_url("school", "18c2f0a1b2c3d4e5") and "#all/18c2f0a1b2c3d4e5" in urls[0]
    assert urls[1].startswith("https://classroom.google.com/") and len(rows) == 2
    assert gmail_url("school", "x'><script>") is None and gmail_url("other", "18c2f0a1b2") is None
