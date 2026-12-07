import json

import pytest

from dashboard.ai.tasks import DAILY_LIMIT, TaskLimit, Tasks, run_one
from dashboard.bot import BotContext, handle_update
from dashboard.store import MemoryStore
from dashboard.web import handle_task


def test_one_task_at_a_time_and_daily_limit(now):
    tasks = Tasks(MemoryStore())
    first = tasks.create("разбери письма учителей за месяц", now)
    with pytest.raises(TaskLimit):
        tasks.create("найди в Drive всё по IA", now)
    tasks.save(first.__class__(**{**first.__dict__, "status": "done"}))
    for _ in range(DAILY_LIMIT - 1):
        t = tasks.create("найди в Drive всё по IA", now)
        tasks.save(t.__class__(**{**t.__dict__, "status": "done"}))
    with pytest.raises(TaskLimit):
        tasks.create("ещё одна задача", now)
    with pytest.raises(TaskLimit):
        Tasks(MemoryStore()).create("hi", now)


def test_run_one_saves_report_and_notifies_once(now):
    tasks, notified = Tasks(MemoryStore()), []
    task = tasks.create("найди в Drive всё по IA", now)

    def work(goal, progress):
        progress("Ищу в Drive: IA")
        assert tasks.get(task.id).step == "Ищу в Drive: IA"
        return "# Итог"

    assert run_one(tasks, task.id, work, notified.append, lambda: now) == "done"
    assert run_one(tasks, task.id, work, notified.append, lambda: now) == "skipped"
    saved = tasks.get(task.id)
    assert saved.report == "# Итог" and saved.status == "done" and len(notified) == 1
    assert "report" not in saved.summary()


def test_failed_task_keeps_no_details(now):
    tasks = Tasks(MemoryStore())
    task = tasks.create("найди в Drive всё по IA", now)

    def boom(goal, progress):
        raise RuntimeError("token=abc")

    assert run_one(tasks, task.id, boom, lambda t: None, lambda: now) == "failed"
    assert "abc" not in json.dumps(tasks.get(task.id).__dict__)


def test_bad_task_ids_are_ignored():
    assert Tasks(MemoryStore()).get("../x") is None


def test_task_endpoint_needs_secret():
    assert handle_task(None, b'{"id":"a"}', cron_secret="s", run=lambda i: "done").status == 401
    assert handle_task("Bearer s", b"nope", cron_secret="s", run=lambda i: "done").status == 400
    assert handle_task("Bearer s", b'{"id":"a1"}', cron_secret="s", run=lambda i: i).body == {"status": "a1"}


class Tg:
    def __init__(self):
        self.messages = []

    def send_message(self, chat_id, text, **_):
        self.messages.append(text)

    def send_typing(self, chat_id):
        pass


def test_bot_task_command(now):
    tg, goals = Tg(), []
    ctx = BotContext(1, tg, lambda _: "", lambda: now, start_task=lambda g: goals.append(g) or "Взял")
    upd = lambda t: {"message": {"chat": {"id": 1}, "from": {"id": 1}, "text": t}}  # noqa: E731
    handle_update(upd("/task найди в Drive всё по IA"), ctx)
    handle_update(upd("/task"), ctx)
    assert goals == ["найди в Drive всё по IA"]
    assert tg.messages[0] == "Взял" and "/task" in tg.messages[1]
