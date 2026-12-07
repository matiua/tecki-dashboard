from datetime import date, datetime

from dashboard import config
from dashboard.school import SchoolDatesSource, back_to_school, is_school_day, lessons, next_break, week_letter


def test_today_is_week_a_friday():
    day = date(2026, 12, 4)
    assert week_letter(day) == "A"
    got = [(l.period, l.subject) for l in lessons(day)]
    assert got == [("P1", "Physics HL"), ("P2", "Eng Lang & Lit SL"), ("P3", "Physics HL"),
                   ("P4", "Economics HL"), ("P5", "Biology HL"), ("P6", "")]
    assert lessons(day)[-1].free


def test_weeks_alternate_and_skip_holidays():
    assert week_letter(date(2026, 12, 7)) == "B"
    assert week_letter(date(2026, 11, 27)) == "B"
    assert week_letter(date(2026, 11, 2)) != week_letter(date(2026, 10, 12))  # half term weeks are not counted
    assert week_letter(date(2026, 10, 19)) is None


def test_days_off():
    assert not is_school_day(date(2026, 12, 5))  # Saturday
    assert not is_school_day(date(2026, 12, 14))  # Christmas holidays
    assert not is_school_day(date(2027, 5, 3))  # bank holiday
    assert back_to_school(date(2026, 12, 12)) == date(2027, 1, 6)


def test_last_day_of_term_ends_at_noon():
    day = date(2026, 12, 11)
    assert all(l.start.hour < 12 for l in lessons(day)) and len(lessons(day)) == 3  # P3 ends at 12:00


def test_week_b_wednesday_starts_free():
    day = date(2026, 12, 9)
    assert [l.free for l in lessons(day)][:2] == [True, True] and lessons(day)[2].subject == "Theory of Knowledge"


def test_next_break_and_key_dates():
    assert next_break(date(2026, 12, 4)) == ("каникулы", date(2026, 12, 12))
    assert next_break(date(2027, 1, 10)) == ("half term", date(2027, 2, 13))
    now = datetime(2026, 12, 4, 7, 0, tzinfo=config.TZ)
    titles = [e.title for e in SchoolDatesSource().fetch(now)]
    assert titles == ["Prizegiving (обязательно для всех)", "Конец четверти"]


def test_lessons_tool_for_tomorrow_is_week_b_monday_after_weekend():
    import json

    from dashboard.ai.tools import ToolBox, run_tool

    now = datetime(2026, 12, 4, 18, 0, tzinfo=config.TZ)
    box = ToolBox(search=None, calendar=None, overview=None, now=lambda: now)
    data = json.loads(run_tool("get_lessons", {"days_ahead": 3}, box))
    assert [d["school_day"] for d in data["days"]] == [True, False, False, True]
    monday = data["days"][3]
    assert monday["week"] == "B" and monday["lessons"][0]["subject"] == "Eng Lang & Lit SL"
    assert monday["lessons"][3] == {"period": "P4", "time": "12:05-13:00", "free": True}


def test_bell_times_and_breaks():
    from dashboard.school import breaks

    day = date(2026, 12, 4)
    assert [(l.start.strftime("%H:%M"), l.end.strftime("%H:%M")) for l in lessons(day)][:2] == [("08:50", "09:45"), ("09:50", "10:45")]
    assert [(n, a.strftime("%H:%M")) for n, a, _ in breaks(day)] == [
        ("Регистрация", "08:30"), ("Перемена", "10:45"), ("Обед", "13:00"), ("Регистрация", "14:00")]
    assert [n for n, _, _ in breaks(date(2026, 12, 11))] == ["Регистрация", "Перемена"]  # last day ends at noon
    assert breaks(date(2026, 12, 5)) == []  # Saturday
