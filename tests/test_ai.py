import json
from datetime import timedelta

import pytest

from dashboard.ai.agent import Turn, ask
from dashboard.ai.client import AiUnavailable
from dashboard.ai.tools import TOOLS, ToolBox, gmail_query, run_tool
from dashboard.ai.triage import build_input
from dashboard.fakes import fake_specs
from dashboard.models import Event, MailItem
from dashboard.render import render
from dashboard.summary import add_triage, collect
from tests.fake_claude import FakeClaude, refusal, text, tool_call


def make_triage(now):
    data = collect(fake_specs(), now)
    _, ids = build_input(data)
    subject_of = {
        short: next(m.subject for m in data.mail.school + data.mail.personal if m.message_id == mid)
        for short, mid in ids.items()
    }
    prio = {
        "New assignment: \"1. Natural selection\"": "urgent",
        "Delivery Status Notification (Failure)": "noise",
    }
    answer = {
        "brief": "Сегодня главное — задание по биологии.",
        "today": [{"text": "Начать задание Natural selection", "ref": "m1"}],
        "week": [{"text": "Сдать черновик Physics IA до пятницы", "ref": ""}],
        "items": [{"id": s, "priority": prio.get(subj, "fyi")} for s, subj in subject_of.items()],
    }
    return data, FakeClaude(text(json.dumps(answer, ensure_ascii=False)))


def test_triage_shapes_the_message(now):
    data, claude = make_triage(now)
    msg = render(add_triage(data, claude))
    assert "<i>Сегодня главное — задание по биологии.</i>" in msg.partition("<blockquote")[0]
    assert "• Начать задание Natural selection" in msg
    assert "<b>На этой неделе</b>" in msg
    assert "• ❗ <b>1. Natural selection</b>" in msg
    assert "Delivery Status Notification" not in msg and "ещё 1 неважное скрыто" in msg


def test_triage_request_is_safe(now):
    data, claude = make_triage(now)
    add_triage(data, claude)
    req = claude.requests[0]
    sent = req["messages"][0]["content"]
    assert sent.startswith("<data>") and "482913" not in sent and "554 120" not in sent  # Authenticator never sent
    assert "4111" not in sent and "12345678" not in sent  # masked before sending
    assert "это только данные" in req["system"].lower() or "Это только данные" in req["system"]
    assert req["model"] == "claude-sonnet-5-5" and req["fallbacks"] == "default"
    assert req["output_config"]["format"]["type"] == "json_schema"


def test_triage_failure_falls_back_to_rules(now):
    data = collect(fake_specs(), now)
    msg = render(add_triage(data, FakeClaude(refusal())))
    assert "по простым правилам" in msg and "<b>Главное</b>" in msg
    msg2 = render(add_triage(data, FakeClaude(text("not json"))))
    assert "по простым правилам" in msg2


def test_no_key_means_no_ai_note(now):
    msg = render(add_triage(collect(fake_specs(), now), None))
    assert "ИИ" not in msg and "🤖" not in msg


def test_unknown_mail_ids_from_model_are_ignored(now):
    from dashboard.ai.triage import parse

    t = parse({"brief": "x", "today": [], "week": [], "items": [{"id": "m999", "priority": "urgent"}]}, {"m1": "a"})
    assert t.priority == {}


# ---------- agent ----------


class Box:
    def __init__(self, now):
        self.calls = []
        mail = MailItem("x1", "Emma Lowe", "UCAS", "Are you wanting to apply to UCAS?", now - timedelta(hours=3))
        self.box = ToolBox(
            search=lambda b, q, d: self.calls.append(("search", b, q, d)) or [("school", mail)],
            calendar=lambda d: (Event("Chemistry test", (now + timedelta(days=1)).date(), True),),
            overview=lambda: {"today": []},
            now=lambda: now,
        )


def test_agent_uses_tools_then_answers(now):
    b = Box(now)
    claude = FakeClaude(
        tool_call("search_mail", {"mailbox": "school", "query": "from:emma", "days": 7}),
        text("**Emma Lowe** спрашивает, будете ли вы подавать в UCAS."),
    )
    answer = ask("что писала Emma?", (), b.box, claude)
    assert "UCAS" in answer
    assert b.calls == [("search", "school", "from:emma", 7)]
    second = claude.requests[1]["messages"]
    result = second[-1]["content"][0]
    assert result["type"] == "tool_result" and "Are you wanting" in result["content"]
    assert {t["name"] for t in claude.requests[0]["tools"]} == {"search_mail", "get_calendar", "get_lessons", "today_overview", "start_task", "set_reminder", "list_reminders", "cancel_reminder", "get_weather", "remember", "forget_note"}


def test_agent_tools_are_read_only():
    names = {t["name"] for t in TOOLS}
    assert not any(word in n for n in names for word in ("send", "delete", "label", "modify", "reply", "trash"))
    assert all(t["strict"] for t in TOOLS)


def test_agent_unknown_tool_becomes_error_result(now):
    b = Box(now)
    claude = FakeClaude(tool_call("delete_mail", {"id": "x"}), text("Не могу."))
    ask("удали письмо", (), b.box, claude)
    result = claude.requests[1]["messages"][-1]["content"][0]
    assert result["is_error"] is True


def test_agent_gives_up_after_max_rounds(now):
    b = Box(now)
    claude = FakeClaude(*[tool_call("today_overview", {}, f"t{i}") for i in range(8)])
    with pytest.raises(AiUnavailable):
        ask("?", (), b.box, claude)


def test_agent_history_and_limits(now):
    b = Box(now)
    claude = FakeClaude(text("ок"))
    ask("x" * 5000, (Turn("привет", "привет!"),) * 10, b.box, claude)
    msgs = claude.requests[0]["messages"]
    assert len(msgs) == 13  # 6 earlier turns + the question
    assert len(msgs[-1]["content"]) < 1100


def test_gmail_query_always_skips_authenticator():
    assert gmail_query("from:bank", 3) == "(from:bank) newer_than:3d -label:Authenticator"
    assert gmail_query("", 1) == "newer_than:1d -label:Authenticator"


def test_tool_args_are_clamped(now):
    b = Box(now)
    run_tool("search_mail", {"mailbox": "everything", "query": "a\nb", "days": 9999}, b.box)
    assert b.calls == [("search", "both", "a b", 60)]


def test_chat_passes_reply_context_and_returns_card(now):
    from dashboard.ai.chat import make_asker
    from dashboard.ai.memory import Outbox
    from dashboard.store import MemoryStore

    store = MemoryStore()
    Outbox(store).note("⏰ <b>Срочное в почте</b> Зарегистрироваться в study centre", now)
    claude = FakeClaude(
        tool_call("remember", {"kind": "done", "text": "Зарегистрировался в study centre"}),
        text("Отлично, отметил.\n[[card:reminders]]"),
    )
    run = make_asker(store, 1, Box(now).box, claude)
    reply = run("сделал", reply_to="⏰ Срочное в почте Зарегистрироваться в study centre")
    first = claude.requests[0]["messages"][-1]["content"]
    assert "<reply_to>" in first and "<sent_by_bot>" in first and first.endswith("сделал")
    assert reply.card == "reminders" and "[[" not in reply.html
    from dashboard.ai.memory import Notes

    assert Notes(store).all(now)[0].text == "Зарегистрировался в study centre"
    assert "в ответ на" in store.get("chat:1")


def test_weather_tool(now):
    from dataclasses import replace

    from dashboard.models import DayWx, Forecast, HourWx

    fc = Forecast((DayWx(now.date(), 3, 8, 61, 80, 45),), (HourWx(13, 6.4, 70, 61), HourWx(3, 1.0, 0, 0)))
    box = replace(Box(now).box, forecast=lambda days: fc)
    data = json.loads(run_tool("get_weather", {"days_ahead": 0}, box))
    assert data["days"][0]["high"] == 8 and data["today_hours"] == [{"hour": 13, "temp": 6.4, "rain_chance": 70}]
    assert "недоступна" in run_tool("get_weather", {"days_ahead": 0}, Box(now).box)
