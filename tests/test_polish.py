"""Fixes from the Dec 2026 polish pass: evening brief, rain wording, duplicate lessons."""
from datetime import datetime, timedelta

from dashboard import config
from dashboard.cards.cards import rain_text
from dashboard.fakes import fake_specs
from dashboard.models import Event
from dashboard.payload import duplicates_lesson
from dashboard.school import Lesson
from dashboard.summary import collect


def test_triage_input_says_what_time_it_is(now):
    from dashboard.ai.triage import build_input

    text, _ = build_input(collect(fake_specs(), now))
    assert f'"now": "{now.astimezone(config.TZ):%H:%M}"' in text


def test_brief_cache_key_changes_when_something_is_marked_done(monkeypatch):
    from dashboard import web
    from dashboard.store import MemoryStore

    store = MemoryStore()
    calls = []
    monkeypatch.setattr(web, "default_store", lambda: store)
    monkeypatch.setattr(web, "collect", lambda specs, at: None)
    monkeypatch.setattr(web, "add_triage", lambda data, client, done: done)
    monkeypatch.setattr(web, "brief_payload", lambda done: calls.append(done) or {"ai": "on", "n": len(done)})
    at = datetime(2026, 12, 7, 9, 0, tzinfo=config.TZ)
    assert web._cached_brief(at, object())["n"] == 0
    assert web._cached_brief(at, object())["n"] == 0 and len(calls) == 1  # cached
    store.set("notes", '[{"id": "a1", "kind": "done", "text": "Зарегистрироваться в study centre", "at": "%s"}]' % at.isoformat())
    assert web._cached_brief(at, object())["n"] == 1 and len(calls) == 2  # a tick invalidates


def test_evening_gets_its_own_brief(monkeypatch):
    from dashboard import web
    from dashboard.store import MemoryStore

    store = MemoryStore()
    calls = []
    monkeypatch.setattr(web, "default_store", lambda: store)
    monkeypatch.setattr(web, "collect", lambda specs, at: None)
    monkeypatch.setattr(web, "add_triage", lambda data, client, done: done)
    monkeypatch.setattr(web, "brief_payload", lambda done: calls.append(1) or {"ai": "on"})
    morning = datetime(2026, 12, 7, 9, 0, tzinfo=config.TZ)
    web._cached_brief(morning, object())
    web._cached_brief(morning.replace(hour=18), object())
    assert len(calls) == 2


def test_rain_text_reads_like_a_person_wrote_it():
    assert rain_text(8) == "Сухо"
    assert rain_text(25) == "Дождь вряд ли, 25%"
    assert rain_text(55) == "Возможен дождь, 55%"
    assert rain_text(90) == "Будет дождь, 90%"
    assert rain_text(5, snow=True) == "Без осадков"


def test_calendar_invite_inside_a_lesson_is_a_duplicate():
    start = datetime(2026, 12, 7, 8, 50, tzinfo=config.TZ)
    physics = Lesson("1", start, start + timedelta(minutes=55), "Physics HL", room="S11")
    invite = Event(title="Physics lesson", start=start + timedelta(minutes=10))
    football = Event(title="Football practice", start=start + timedelta(minutes=10))
    later = Event(title="Physics lesson", start=start + timedelta(hours=3))
    assert duplicates_lesson(invite, [physics])
    assert not duplicates_lesson(football, [physics])
    assert not duplicates_lesson(later, [physics])


# --- full letter in the Mini App -----------------------------------------------------------------

import base64
import json

from tests.test_webapp import NOW, OWNER, TOKEN, signed


def _letter_call(monkeypatch, user=OWNER, letter=None, **body):
    from dashboard.web import handle_app

    monkeypatch.setattr("dashboard.webapp_auth.time.time", lambda: NOW)
    raw = json.dumps({"initData": signed(user_id=user), "mode": "letter", **body}).encode()
    return handle_app(raw, bot_token=TOKEN, owner_id=OWNER, letter=letter or (lambda a, m: {"text": f"{a}:{m}"}))


def test_letter_is_only_for_the_owner(monkeypatch):
    assert _letter_call(monkeypatch, user=999, acct="school", id="abc12345").status == 403


def test_letter_checks_mailbox_and_id(monkeypatch):
    assert _letter_call(monkeypatch, acct="nope", id="abc12345").status == 400
    for invalid in ([], {}, None):
        assert _letter_call(monkeypatch, acct=invalid, id="abc12345").status == 400
    assert _letter_call(monkeypatch, acct="school", id=5).status == 400
    resp = _letter_call(monkeypatch, acct="school", id="abc12345")
    assert resp.status == 200 and resp.body == {"letter": {"text": "school:abc12345"}}


def test_closed_letter_is_refused(monkeypatch):
    from dashboard.sources.deep import NotAllowed

    def closed(a, m):
        raise NotAllowed("Authenticator")

    assert _letter_call(monkeypatch, letter=closed, acct="personal", id="abc12345").status == 403


class _FakeGmail:
    def __init__(self, labels, sender="Bank <no-reply@bank.com>", text="Your code is 482913. Card 4111 1111 1111 1234"):
        self.labels, self.sender, self.text = labels, sender, text

    def get(self, url, params=None):
        if url.endswith("/labels"):
            return {"labels": [{"id": "L_AUTH", "name": "Authenticator"}]}
        data = base64.urlsafe_b64encode(self.text.encode()).decode().rstrip("=")
        return {"labelIds": self.labels, "payload": {
            "headers": [{"name": "From", "value": self.sender}, {"name": "Subject", "value": "Hi"}],
            "mimeType": "text/plain", "body": {"data": data}}}


def test_owner_letter_masks_codes_and_cards():
    from dashboard.sources.deep import owner_letter

    out = owner_letter(_FakeGmail(["INBOX"]), "abc12345")
    assert "482913" not in out["text"] and "4111" not in out["text"] and "1234" in out["text"]
    assert out["from"] == "Bank"


def test_owner_letter_never_opens_authenticator_mail():
    import pytest

    from dashboard.sources.deep import NotAllowed, owner_letter

    with pytest.raises(NotAllowed):
        owner_letter(_FakeGmail(["L_AUTH"]), "abc12345")


def test_agent_still_reads_only_school_letters():
    import pytest

    from dashboard.sources.deep import NotAllowed, read_letter

    with pytest.raises(NotAllowed):
        read_letter(_FakeGmail(["INBOX"]), "abc12345")


def test_card_icons_cover_every_subject_and_are_bundled():
    from dashboard.cards.b2 import ICONS3D, SUBJECT_3D, subject_3d, weather_3d

    assert subject_3d("German B SL") == "s_german" and subject_3d("Theory of Knowledge") == "s_tok"
    assert subject_3d("Eng Lang & Lit SL") == "s_english" and subject_3d("Something new") == "s_event"
    assert weather_3d(0, night=True) == "w_moon" and weather_3d(61) == "w_rain"
    names = {n for _, n in SUBJECT_3D} | {"s_event", "w_sun", "w_moon", "w_rain", "w_cloud", "x_week", "x_tasks"}
    assert all((ICONS3D / f"{n}.webp").is_file() for n in names)


def test_pack_list_for_tomorrow_has_kit_for_games(now):
    from dashboard.payload import to_payload

    payload = to_payload(collect(fake_specs(), now))
    assert isinstance(payload["take_tomorrow"], list)
    assert all(set(t) == {"kind", "text", "why"} for t in payload["take_tomorrow"])
