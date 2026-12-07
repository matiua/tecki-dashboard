import hashlib
import hmac
import json
from urllib.parse import urlencode
from datetime import datetime

from dashboard import config

from dashboard.fakes import fake_specs
from dashboard.payload import to_payload
from dashboard.summary import collect
from dashboard.web import handle_app
from dashboard.webapp_auth import verify_init_data

TOKEN = "123:abc"
OWNER = 111
NOW = 1_800_000_000


def signed(user_id: int = OWNER, auth_date: int = NOW, token: str = TOKEN) -> str:
    fields = {"auth_date": str(auth_date), "query_id": "q", "user": json.dumps({"id": user_id, "first_name": "V"})}
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


def test_valid_init_data():
    assert verify_init_data(signed(), TOKEN, now=NOW + 60)["id"] == OWNER


def test_wrong_token_rejected():
    assert verify_init_data(signed(token="other"), TOKEN, now=NOW) is None


def test_tampered_user_rejected():
    data = signed().replace("%22id%22%3A+111", "%22id%22%3A+222")
    assert verify_init_data(data, TOKEN, now=NOW) is None


def test_stale_rejected():
    assert verify_init_data(signed(), TOKEN, now=NOW + 2 * 24 * 3600) is None


def test_garbage_rejected():
    assert verify_init_data("", TOKEN) is None
    assert verify_init_data("not a query", TOKEN) is None
    assert verify_init_data("x=" + "a" * 5000, TOKEN) is None


def call(body: bytes, build=lambda at: {"ok": 1}):
    return handle_app(body, bot_token=TOKEN, owner_id=OWNER, build=build)


def test_app_requires_owner(monkeypatch):
    monkeypatch.setattr("dashboard.webapp_auth.time.time", lambda: NOW)
    assert call(json.dumps({"initData": signed(user_id=999)}).encode()).status == 403
    assert call(json.dumps({"initData": "hash=x"}).encode()).status == 403
    assert call(b"{}").status == 403


def test_app_returns_data_for_owner(monkeypatch):
    monkeypatch.setattr("dashboard.webapp_auth.time.time", lambda: NOW)
    resp = call(json.dumps({"initData": signed()}).encode())
    assert (resp.status, resp.body) == (200, {"ok": 1})


def test_app_bad_bodies():
    assert call(b"{not json").status == 400
    assert call(b"x" * 40000).status == 413
    assert call(b'"just a string"').status == 403


def test_app_build_failure_is_generic(monkeypatch):
    monkeypatch.setattr("dashboard.webapp_auth.time.time", lambda: NOW)

    def boom(at):
        raise RuntimeError("secret detail")

    resp = call(json.dumps({"initData": signed()}).encode(), build=boom)
    assert resp.status == 500 and "secret" not in json.dumps(resp.body)


def test_payload_shape(now):
    p = to_payload(collect(fake_specs(), now))
    assert p["date"] == "Пятница, 4 декабря"
    assert [g["kind"] for g in p["school"]] == ["assignment", "announcement", "letter", "shared", "system"]
    assert p["stats"]["assignments"] == 1
    assert p["personal"]["counts"] == [{"label": "Платежи", "n": 1}, {"label": "Заказы", "n": 2}]
    assert p["deadlines"][0] == {"title": "Chemistry test", "when": "завтра", "urgency": "soon", "iso": "2026-12-05"}
    assert "<" not in json.dumps(p, ensure_ascii=False).replace("&", "")  # plain text, masked
    assert "4111" not in json.dumps(p)


def test_payload_when_everything_failed(now):
    p = to_payload(collect(fake_specs(fail=("Gmail", "Gmail (школа)", "Google Calendar", "Google Calendar (школа)", "MapLift")), now))
    assert p["school"] is None and p["personal"] is None and p["events"] is None and p["deadlines"] is None
    assert len(p["failed"]) == 5


def owner_call(monkeypatch, **body):
    monkeypatch.setattr("dashboard.webapp_auth.time.time", lambda: NOW)
    asked = []

    def answer(q, history):
        asked.append((q, history))
        return "**Сдать** IA"

    resp = handle_app(
        json.dumps({"initData": signed(), **body}).encode(), bot_token=TOKEN, owner_id=OWNER,
        build=lambda at: {"ok": 1}, brief=lambda at: {"ai": "on", "brief": "b"}, answer=answer,
    )
    return resp, asked


def test_app_brief_mode(monkeypatch):
    resp, _ = owner_call(monkeypatch, mode="brief")
    assert resp.body == {"ai": "on", "brief": "b"}


def test_app_ask_mode_passes_question_and_history(monkeypatch):
    resp, asked = owner_call(monkeypatch, mode="ask", question="что сдать?", history=[{"q": "a", "a": "b"}])
    assert resp.body == {"ai": "on", "answer": "**Сдать** IA", "links": []}
    assert asked[0][0] == "что сдать?" and asked[0][1][0].answer == "b"


def test_app_ask_rejects_bad_input(monkeypatch):
    for body in (
        {"question": ""},
        {"question": "x" * 1001},
        {"question": "ok", "history": "nope"},
        {"question": "ok", "history": [{"q": 1, "a": "b"}]},
        {"question": "ok", "history": [{"q": "a", "a": "b"}] * 5},
    ):
        resp, asked = owner_call(monkeypatch, mode="ask", **body)
        assert resp.status == 400 and asked == []


def test_app_ask_needs_owner(monkeypatch):
    monkeypatch.setattr("dashboard.webapp_auth.time.time", lambda: NOW)
    asked = []
    resp = handle_app(
        json.dumps({"initData": signed(user_id=999), "mode": "ask", "question": "почта?"}).encode(),
        bot_token=TOKEN, owner_id=OWNER, answer=lambda q, h: asked.append(q) or "x",
    )
    assert resp.status == 403 and asked == []


def test_brief_payload_hides_fyi():
    from datetime import datetime, timezone

    from dashboard.models import SummaryData, Triage
    from dashboard.web import brief_payload

    data = SummaryData(now=datetime.now(timezone.utc), mail=None, events=None, leads=None,
                       triage=Triage("кратко", ("a",), (), {"m1": "urgent", "m2": "fyi"}))
    assert brief_payload(data)["priority"] == {"m1": "urgent"}


def test_payload_items_carry_ids(now):
    data = to_payload(collect(fake_specs(), now))
    ids = [m["id"] for g in data["school"] for m in g["items"]] + [m["id"] for m in data["personal"]["items"]]
    assert ids and all(ids)


def test_app_task_modes(monkeypatch):
    from dashboard.ai import tasks as tasks_mod
    from dashboard.store import MemoryStore

    monkeypatch.setattr("dashboard.webapp_auth.time.time", lambda: NOW)
    monkeypatch.setattr("dashboard.ai.client.make_client", lambda *a, **k: object())
    kicked = []
    monkeypatch.setattr(tasks_mod, "kick", kicked.append)
    store = MemoryStore()

    def go(**body):
        return handle_app(json.dumps({"initData": signed(), **body}).encode(),
                          bot_token=TOKEN, owner_id=OWNER, tasks_store=store)

    started = go(mode="task_start", goal="найди в Drive всё по IA").body["task"]
    assert kicked == [started["id"]] and started["status"] == "queued"
    assert go(mode="task_start", goal="ещё задача").body["error"]
    assert [t["id"] for t in go(mode="tasks").body["tasks"]] == [started["id"]]
    assert go(mode="task", id=started["id"]).body["task"]["goal"] == "найди в Drive всё по IA"
    assert go(mode="task", id="nope").status == 404
    assert go(mode="task_start", goal="x" * 1001).status == 400


def test_task_modes_need_owner(monkeypatch):
    monkeypatch.setattr("dashboard.webapp_auth.time.time", lambda: NOW)
    resp = handle_app(json.dumps({"initData": signed(user_id=5), "mode": "tasks"}).encode(),
                      bot_token=TOKEN, owner_id=OWNER)
    assert resp.status == 403


def test_payload_has_a_week_of_days(now):
    days = to_payload(collect(fake_specs(), now))["days"]
    assert len(days) == 7
    friday, saturday = days[0], days[1]
    assert (friday["iso"], friday["short"], friday["num"]) == ("2026-12-04", "Пт", 4)
    assert friday["week"] == "A" and friday["lessons"][0]["subject"] == "Physics HL"
    assert friday["lessons"][0]["time"] == "08:50" and friday["lessons"][0]["end"] == "09:45"
    assert saturday["lessons"] == [] and saturday["sub"] == "Выходной"
    assert all({"title", "time"} <= set(e) for d in days for e in d["events"])


def test_payload_events_carry_their_date(now):
    events = to_payload(collect(fake_specs(), now))["events"]
    assert events and all(len(e["iso"]) == 10 for e in events)


def test_days_keep_lessons_when_calendar_fails(now):
    fail = ("Google Calendar", "Google Calendar (школа)")
    days = to_payload(collect(fake_specs(fail=fail), now))["days"]
    assert days[0]["lessons"] and all(d["events"] == [] for d in days)


def _tick_call(monkeypatch, store, **body):
    monkeypatch.setattr("dashboard.webapp_auth.time.time", lambda: NOW)
    return handle_app(json.dumps({"initData": signed(), **body}).encode(), bot_token=TOKEN, owner_id=OWNER,
                      build=lambda at: {"ok": 1}, tasks_store=store)


def test_tick_is_saved_where_the_bot_sees_it_and_can_be_undone(monkeypatch):
    from dashboard.ai.memory import Notes
    from dashboard.store import MemoryStore

    store = MemoryStore()
    resp = _tick_call(monkeypatch, store, mode="tick", text="Отдать consent form", done=True)
    assert resp.status == 200 and resp.body["done"] == ["Отдать consent form"]
    assert [n.kind for n in Notes(store).all()] == ["done"]
    assert _tick_call(monkeypatch, store, mode="summary").body["done"] == ["Отдать consent form"]
    resp = _tick_call(monkeypatch, store, mode="tick", text="отдать  consent form", done=False)
    assert resp.body["done"] == [] and Notes(store).all() == []


def test_tick_rejects_bad_input(monkeypatch):
    from dashboard.store import MemoryStore

    store = MemoryStore()
    for body in ({"text": "", "done": True}, {"text": "x" * 301, "done": True}, {"text": "ok ok", "done": "yes"}):
        assert _tick_call(monkeypatch, store, mode="tick", **body).status == 400


def test_triage_input_lists_what_is_already_done(now):
    from dashboard.ai.triage import build_input

    text, _ = build_input(collect(fake_specs(), now), ("Отдать consent form",))
    assert '"already_done": ["Отдать consent form"]' in text


def test_snooze_hides_an_item_for_today_only(monkeypatch):
    from datetime import timedelta

    from dashboard.store import MemoryStore
    from dashboard.web import snoozed

    store = MemoryStore()
    resp = _tick_call(monkeypatch, store, mode="snooze", text="Отдать  consent form")
    assert resp.status == 200 and resp.body["snoozed"] == ["отдать consent form"]
    assert _tick_call(monkeypatch, store, mode="summary").body["snoozed"] == ["отдать consent form"]
    tomorrow = datetime.now(config.TZ) + timedelta(days=1)
    assert snoozed(store, tomorrow) == []
    resp = _tick_call(monkeypatch, store, mode="snooze", text="отдать consent form", snooze=False)
    assert resp.body["snoozed"] == []
    assert _tick_call(monkeypatch, store, mode="snooze", text="", snooze=True).status == 400


def test_week_done_counts_from_monday(monkeypatch):
    from dashboard.ai.memory import Notes
    from dashboard.store import MemoryStore
    from dashboard.web import week_done

    store = MemoryStore()
    friday = datetime(2026, 12, 4, 12, 0, tzinfo=config.TZ)
    Notes(store).add("done", "Старое дело", datetime(2026, 11, 29, 20, 0, tzinfo=config.TZ))  # Sunday
    Notes(store).add("done", "Эссе по истории", datetime(2026, 11, 30, 9, 0, tzinfo=config.TZ))
    Notes(store).add("fact", "Люблю футбол", friday)
    assert week_done(store, friday) == 1
    resp = _tick_call(monkeypatch, store, mode="tick", text="Сдать физику", done=True)
    assert "week_done" in resp.body


def _open_meteo(method, url, params=None, **_):
    times = [f"2026-12-0{d}T{h:02d}:00" for d in (4, 5) for h in range(24)]
    return {
        "daily": {"time": ["2026-12-04", "2026-12-05"], "temperature_2m_min": [3, 2], "temperature_2m_max": [9, 7],
                  "weather_code": [61, 3], "wind_speed_10m_max": [22, 10]},
        "hourly": {"time": times, "temperature_2m": [5 + (i % 24) / 6 for i in range(48)],
                   "precipitation_probability": [80 if d == 4 and 13 <= h <= 15 else 60 if d == 5 and h == 9 else 5
                                                 for d in (4, 5) for h in range(24)],
                   "weather_code": [61] * 48, "is_day": [1 if 8 <= h < 16 else 0 for _ in (4, 5) for h in range(24)]},
    }


def test_weather_has_hours_and_rain_only_today():
    from dashboard.sources.weather import WeatherSource

    w = WeatherSource(fetch=_open_meteo).fetch(datetime(2026, 12, 4, 7, 0, tzinfo=config.TZ))
    assert w.rain_hours == (13, 14, 15)  # tomorrow's 9:00 rain stays out
    assert len(w.hours) == 48 and w.hours[0].night and not w.hours[10].night and w.hours[30].day == 1


def test_payload_weather_strip_tip_and_bag(monkeypatch):
    from dashboard.models import Event, SummaryData
    from dashboard.sources.weather import WeatherSource

    at = datetime(2026, 12, 4, 22, 0, tzinfo=config.TZ)
    w = WeatherSource(fetch=_open_meteo).fetch(at)
    games = Event(title="Football match vs Bootham", start=datetime(2026, 12, 4, 14, 0, tzinfo=config.TZ))
    p = to_payload(SummaryData(now=at, events=(games,), weather=w))
    hours = p["weather"]["hours"]
    assert [h["t"] for h in hours] == ["Сейчас", "23", "00", "01", "02", "03"]
    assert hours[0]["night"] is True and p["weather"]["now"] == round(5 + 22 / 6)
    assert p["weather"]["tip"] == "Дождь с 13:00 до 16:00"
    assert p["weather"]["tonight"]["low"] == 5
    kinds = [t["kind"] for t in p["take"]]
    assert kinds[:1] == ["umbrella"] and "kit" in kinds
