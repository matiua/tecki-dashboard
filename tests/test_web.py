import json

from dashboard.bot import BotContext
from dashboard.store import MemoryStore
from dashboard.web import handle_cron, handle_webhook


def cron(auth, **kw):
    defaults = dict(cron_secret="s3cret", store=MemoryStore(), build=lambda _: "m", send=lambda _: None)
    return handle_cron(auth, **{**defaults, **kw})


def test_cron_requires_secret(now):
    assert cron(None, now=now).status == 401
    assert cron("Bearer wrong", now=now).status == 401
    assert cron("Bearer s3cret", cron_secret="", now=now).status == 500
    assert cron("Bearer s3cret", now=now).body == {"status": "sent"}


def test_cron_failure_reports_500_without_details(now):
    def boom(_):
        raise ConnectionError("token=abc")

    resp = cron("Bearer s3cret", send=boom, now=now)
    assert resp.status == 500 and "abc" not in json.dumps(resp.body)


def test_webhook_secret(now):
    seen = []
    ctx = BotContext(1, None, lambda _: "", lambda: now)  # type: ignore[arg-type]
    body = json.dumps({"message": {"chat": {"id": 2}, "from": {"id": 2}, "text": "/today"}}).encode()
    assert handle_webhook(None, body, webhook_secret="w", ctx=ctx).status == 401
    assert handle_webhook("x", body, webhook_secret="w", ctx=ctx).status == 401
    assert handle_webhook("w", body, webhook_secret="w", ctx=ctx).status == 200
    assert handle_webhook("w", b"not json", webhook_secret="w", ctx=ctx).status == 200
    assert seen == []


def test_webhook_handles_each_update_once(now):
    sent = []
    tg = type("T", (), {"send_message": lambda self, c, t, **_: sent.append(t), "send_typing": lambda self, c: None})()
    ctx = BotContext(1, tg, lambda _: "", lambda: now)  # type: ignore[arg-type]
    store = MemoryStore()
    body = json.dumps({"update_id": 7, "message": {"chat": {"id": 1}, "from": {"id": 1}, "text": "/help"}}).encode()
    handle_webhook("w", body, webhook_secret="w", ctx=ctx, store=store)
    handle_webhook("w", body, webhook_secret="w", ctx=ctx, store=store)
    assert len(sent) == 1


def test_remind_requires_secret():
    from dashboard.web import handle_remind

    assert handle_remind(None, cron_secret="s", run=lambda: "x").status == 401
    assert handle_remind("Bearer s", cron_secret="s", run=lambda: "x").body == {"status": "x"}


def test_tick_requires_secret():
    from dashboard.web import handle_tick

    assert handle_tick(None, cron_secret="s").status == 401
    assert handle_tick("Bearer s", cron_secret="s", run=lambda: "sent:0").body == {"status": "sent:0"}
