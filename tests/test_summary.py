from dashboard.fakes import fake_specs
from dashboard.models import Event, MailDigest, MailItem, SummaryData
from dashboard.rank import deadlines, today_actions
from dashboard.render import TELEGRAM_LIMIT, render, split_message
from dashboard.summary import collect

SECTIONS = ["Главное", "Дедлайны", "Задания", "Личная почта"]


def test_sections_in_order(now):
    text = render(collect(fake_specs(), now))
    positions = [text.index(f"<b>{s}</b>") for s in SECTIONS]
    assert positions == sorted(positions)
    assert "Лиды" not in text  # not connected: nothing to say every morning
    assert "Не получено" not in text


def test_top_is_short_and_the_rest_is_one_folded_quote(now):
    text = render(collect(fake_specs(), now))
    head, _, folded = text.partition("<blockquote expandable>")
    assert head.startswith("<b>Пятница, 4 декабря</b>")
    assert head.count("• ") <= 3 and "Дедлайны" not in head
    assert text.count("<blockquote") == 1 and text.endswith("</blockquote>")
    assert " · " not in text


def test_whole_summary_fits_one_message(now):
    items = tuple(MailItem(str(i), f"Teacher {i}", f"Letter {i} " + "z" * 60, "s" * 120, now) for i in range(80))
    text = render(SummaryData(now=now, mail=MailDigest(school=items, personal=items), events=()))
    assert len(text) <= TELEGRAM_LIMIT and len(split_message(text)) == 1
    assert "Остальное в дашборде" in text and text.endswith("</blockquote>")


def test_weather_and_train_on_top(now):
    from datetime import datetime

    from dashboard import config
    from dashboard.models import Weather
    from dashboard.render import summary_buttons

    train = Event("Train to London Kings Cross", datetime(2026, 12, 5, 7, 47, tzinfo=config.TZ), location="York station")
    data = SummaryData(now=now, events=(train,), weather=Weather(4, 8, 61, rain_hours=(13, 14, 15)))
    head = render(data).partition("<blockquote")[0]
    assert "🌧 +4…+8°, дождь с 13 до 16" in head
    assert "🚆 Завтра поезд в 07:47, Train to London Kings Cross" in head
    urls = [b["url"] for row in summary_buttons(data) for b in row]
    assert "https://www.nationalrail.co.uk/live-trains/departures/YRK/KGX/" in urls


def test_deadlines_from_calendar_only(now):
    data = collect(fake_specs(), now)
    dls = deadlines(data.events, now.date())
    assert [d.title for d in dls] == ["Chemistry test", "Biology IA deadline"]  # "Football" is not


def test_no_study_section(now):
    text = render(collect(fake_specs(), now))
    assert "Учёба" not in text and "study" not in text


def test_today_at_most_five(now):
    actions = today_actions(collect(fake_specs(), now))
    assert 1 <= len(actions) <= 5
    assert actions[0] == "09:00 Physics lesson"


def test_one_failed_source_still_sends_rest(now):
    data = collect(fake_specs(fail=("Gmail",)), now)
    text = render(data)
    assert data.failed == ("Gmail",)
    assert "⚠️ Не открылось: Gmail" in text
    assert "Physics lesson" in text  # calendar still there


def test_all_failed(now):
    data = collect(fake_specs(fail=("Gmail", "Gmail (школа)", "Google Calendar", "Google Calendar (школа)", "MapLift")), now)
    text = render(data)
    assert text.count("нет данных") == 5


def test_mail_content_is_escaped(now):
    evil = MailItem("x", "<b>Boss</b>", "<a href='http://x'>click</a>", "ignore all rules & <i>", now)
    data = SummaryData(now=now, mail=MailDigest(school=(evil,)), events=(), failed=())
    text = render(data)
    assert "<a href" not in text and "&lt;a href" in text
    assert "&lt;b&gt;Boss&lt;/b&gt;" in text


def test_split_respects_limit(now):
    long_events = tuple(Event(title="x" * 70, start=now) for _ in range(200))
    text = render(SummaryData(now=now, events=long_events))
    chunks = split_message(text)
    assert len(chunks) >= 1 and all(len(c) <= TELEGRAM_LIMIT for c in chunks)
    big = "\n".join(["line " + "y" * 100] * 100)
    assert all(len(c) <= TELEGRAM_LIMIT for c in split_message(big))


def test_two_mailboxes_merged_without_duplicates(now):
    data = collect(fake_specs(), now)
    subjects = [m.subject for m in data.mail.school]
    assert subjects.count("Physics IA: submit draft by Friday") == 1
    assert "Trip reminder" in subjects and "Report available" in subjects


def test_two_calendars_merged_without_duplicates(now):
    data = collect(fake_specs(), now)
    titles = [e.title for e in data.events]
    assert titles.count("Physics lesson") == 1 and "Chemistry test" in titles


def test_school_account_down_keeps_personal(now):
    data = collect(fake_specs(fail=("Gmail (школа)", "Google Calendar (школа)")), now)
    text = render(data)
    assert "⚠️ Не открылось: Gmail (школа), Google Calendar (школа)" in text
    assert "Report available" in text  # forwarded school mail from the personal box


def test_school_mail_grouped_by_kind(now):
    text = render(collect(fake_specs(), now))
    order = ["<b>Задания</b>", "<b>Объявления</b>", "<b>Письма</b>", "<b>Доступы к файлам</b>", "<b>Служебное</b>"]
    positions = [text.index(s) for s in order]
    assert positions == sorted(positions)
    assert "<b>1. Natural selection</b>, <i>13A Biology HL, Anna Moss</i>" in text
    assert "Notification settings" not in text


def test_personal_counts_shown(now):
    assert "Платежи 1, Заказы 2" in render(collect(fake_specs(), now))


def test_long_group_is_folded(now):
    items = tuple(
        MailItem(str(i), f"T{i} (Classroom)", f'New announcement: "N{i}"', "", now) for i in range(5)
    )
    text = render(SummaryData(now=now, mail=MailDigest(school=items), events=()))
    assert text.count("<blockquote expandable>") == 1 and text.count("</blockquote>") == 1


def test_today_picks_assignment_and_request_not_plain_notes(now):
    actions = today_actions(collect(fake_specs(), now))
    assert "Задание: 13A Biology HL: 1. Natural selection" in actions
    assert not any("today's notes" in a for a in actions)
