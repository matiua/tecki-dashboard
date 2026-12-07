from datetime import date, datetime, timedelta

import pytest

from dashboard import config
from dashboard.ai.memory import Notes, NoteError, Outbox, context_text, plain
from dashboard.cards.build import CardData, day_sub, make_card, take_card
from dashboard.models import DayWx, Event, Forecast, HourWx
from dashboard.store import MemoryStore
from dashboard.telegram import TelegramClient, multipart

NOW = datetime(2026, 12, 4, 11, 10, tzinfo=config.TZ)


def test_plain_strips_html():
    assert plain("⏰ <b>Срочное</b>\n<i>Emma</i> &amp; co") == "⏰ Срочное Emma & co"


def test_outbox_keeps_the_latest_few():
    box = Outbox(MemoryStore())
    for n in range(9):
        box.note(f"<b>сообщение {n}</b>", NOW + timedelta(minutes=n))
    recent = box.recent()
    assert len(recent) == 6 and recent[0][1] == "сообщение 8"


def test_notes_add_dedupe_forget_and_expire():
    notes = Notes(MemoryStore())
    a = notes.add("done", "Зарегистрировался в study centre", NOW)
    assert notes.add("done", "зарегистрировался в STUDY centre", NOW).id == a.id
    f = notes.add("fact", "Хожу на rowing по средам", NOW)
    with pytest.raises(NoteError):
        notes.add("secret", "x x x", NOW)
    assert {n.id for n in notes.all(NOW)} == {a.id, f.id}
    later = NOW + timedelta(days=30)
    assert [n.id for n in notes.all(later)] == [f.id]  # done notes fade, facts stay
    assert notes.remove(f.id).text.startswith("Хожу")
    assert notes.remove("nope") is None


def test_context_text_has_all_blocks():
    store = MemoryStore()
    Outbox(store).note("⏰ <b>Срочное в почте</b> study centre", NOW)
    Notes(store).add("done", "Сдал Physics IA draft", NOW)
    Notes(store).add("fact", "Любит короткие ответы", NOW)
    text = context_text(NOW, Outbox(store), Notes(store))
    assert "<sent_by_bot>" in text and "study centre" in text
    assert "<facts>" in text and "<done>" in text
    assert context_text(NOW, Outbox(MemoryStore()), Notes(MemoryStore())) == ""


def test_take_card():
    assert take_card("Завтра 5 уроков\n[[card:day:2026-12-07]]") == ("Завтра 5 уроков", "day:2026-12-07")
    assert take_card("Дождь\n[[card:weather]] [[card:deadlines]]") == ("Дождь", "weather")
    assert take_card("просто текст [[card:evil]]") == ("просто текст [[card:evil]]", None)


def _data(events=()):
    day = NOW.date()
    hours = tuple(HourWx(h, 3 + h / 4, (h * 7) % 100, 61) for h in range(24))
    fc = Forecast(tuple(DayWx(day + timedelta(n), 2, 8, 61 if n % 2 else 3, 60, 20) for n in range(7)), hours)
    return CardData(now=lambda: NOW, calendar=lambda days: tuple(events), forecast=lambda: fc,
                    reminders=lambda: [(NOW + timedelta(hours=7), "Доделать IA")])


@pytest.mark.parametrize("spec", ["weather", "deadlines", "reminders", "day", "day:2026-12-07", "day:2026-12-19", "day:1999-01-01"])
def test_every_card_draws_a_png(spec):
    events = (Event("Physics IA deadline", date(2026, 12, 8)), Event("Rowing", datetime(2026, 12, 4, 17, 0, tzinfo=config.TZ)))
    png = make_card(spec, _data(events))
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 5000


def test_unknown_card_is_none():
    assert make_card("cat", _data()) is None


def test_day_sub_for_school_day_and_holiday():
    assert day_sub(date(2026, 12, 4)).startswith("5 уроков, одно окно, первый Physics HL в 08:50")
    assert day_sub(date(2026, 12, 11)).endswith("до обеда")
    assert day_sub(date(2026, 12, 5)) == "Выходной"
    assert day_sub(date(2026, 12, 20)) == "Уроков нет, снова с 06.01"


def test_send_photo_is_multipart_and_remembered():
    calls, sent = [], []
    tg = TelegramClient("T", fetch=lambda *a, **k: calls.append((a, k)) or {"ok": True}, on_sent=sent.append)
    tg.send_photo(1, b"PNGDATA", "<b>подпись</b>", [[{"text": "x", "url": "https://e.x"}]])
    (method, url), kwargs = calls[0]
    assert url.endswith("/sendPhoto") and kwargs["headers"]["Content-Type"].startswith("multipart/form-data; boundary=")
    assert b"PNGDATA" in kwargs["raw_body"] and b'name="reply_markup"' in kwargs["raw_body"]
    assert sent == ["<b>подпись</b>"]


def test_multipart_shape():
    body = multipart({"chat_id": "1"}, "photo", "a.png", "image/png", b"D", "B")
    assert body.startswith(b"--B\r\n") and body.endswith(b"--B--\r\n")


def test_subject_and_event_icons():
    from dashboard.cards.cards import event_icon, subject_icon

    assert subject_icon("Physics HL") == "atom" and subject_icon("Maths An & App SL") == "calculator"
    assert subject_icon("Theory of Knowledge") == "brain" and subject_icon("Something new") == "cap"
    assert event_icon("Train to London Kings Cross") == "train" and event_icon("IA deadline") == "hourglass"


def test_scene_follows_weather_and_time():
    from dashboard.cards.draw import ART, scene

    assert scene(0, False) == "clear" and scene(3, False) == "cloudy" and scene(61, False) == "rain"
    assert scene(71, False) == "snow" and scene(45, False) == "fog" and scene(95, True) == "storm"
    assert scene(61, True) == "night"
    for name in ("clear", "cloudy", "rain", "snow", "fog", "storm", "night"):
        assert (ART / f"{name}.jpg").is_file()


def test_missing_art_still_draws():
    from dashboard.cards.cards import deadlines_card

    assert deadlines_card([], NOW.date(), art="nope")[:4] == b"\x89PNG"
