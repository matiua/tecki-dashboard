from datetime import date, datetime

from dashboard.sources.calendar import CalendarSource, to_event


def test_to_event_timed_and_all_day():
    timed = to_event({"summary": "Lesson", "start": {"dateTime": "2026-12-04T09:00:00Z"}})
    assert isinstance(timed.start, datetime) and timed.start.hour == 9
    allday = to_event({"summary": "Trip", "start": {"date": "2026-12-05"}})
    assert allday.all_day and allday.day == date(2026, 12, 5)


def test_cancelled_is_dropped():
    assert to_event({"status": "cancelled", "start": {"date": "2026-12-05"}}) is None


def test_source_queries_window_and_sorts(now):
    calls = []

    class Client:
        def get(self, url, params=None):
            calls.append((url, params))
            return {"items": [
                {"summary": "B", "start": {"date": "2026-12-06"}},
                {"summary": "A", "start": {"dateTime": "2026-12-04T10:00:00Z"}},
            ]}

    events = CalendarSource(Client(), ids=("primary",)).fetch(now)
    assert [e.title for e in events] == ["A", "B"]
    params = calls[0][1]
    assert params["timeMin"].startswith("2026-12-04T00:00") and params["timeMax"].startswith("2026-12-19")
    assert params["singleEvents"] == "true"
