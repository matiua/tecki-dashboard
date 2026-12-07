"""Request logic for the two Vercel functions, kept apart from the HTTP plumbing for tests."""
from __future__ import annotations

import hmac
from pathlib import Path
import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable

from . import config
from .bot import BotContext, handle_update
from .scheduler import run_scheduled
from .store import Store, default_store
from .payload import to_payload
from .summary import add_triage, build_message, collect, default_specs
from .webapp_auth import verify_init_data
from .telegram import TelegramClient

log = logging.getLogger("dashboard")
MAX_UPDATE_BYTES = 1_000_000
UPDATE_SEEN_TTL = 3600  # Telegram re-sends an update if we answer slowly; handle each one once


def _morning(at: datetime) -> Any:
    from .ai.client import make_client

    return build_message(default_specs(), at, ai_client=make_client(), done=done_texts(default_store(), at))


MAX_TICK = 300


def done_texts(store: Store, at: datetime) -> tuple[str, ...]:
    """What the student marked as done (dashboard ticks and "сделал" in the chat), newest first."""
    from .ai.memory import Notes

    try:
        return tuple(n.text for n in Notes(store).all(at) if n.kind == "done")
    except Exception as exc:  # noqa: BLE001 - memory is a nicety; the summary still goes out without it
        log.warning("done notes unavailable (%s)", type(exc).__name__)
        return ()


SNOOZE_MAX = 40


def week_done(store: Store, at: datetime) -> int:
    """How many things were ticked off since Monday 00:00 (London)."""
    from .ai.memory import Notes

    local = at.astimezone(config.TZ)
    monday = (local - timedelta(days=local.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        return sum(1 for n in Notes(store).all(at) if n.kind == "done" and datetime.fromisoformat(n.at) >= monday)
    except Exception as exc:  # noqa: BLE001 - a ring on the page, not worth failing the summary
        log.warning("week count unavailable (%s)", type(exc).__name__)
        return 0


def _key(text: str) -> str:
    return " ".join(text.split()).lower()


def snoozed(store: Store, at: datetime) -> list[str]:
    """Items moved to tomorrow today: hidden from «Не забыть» until the day changes."""
    try:
        data = json.loads(store.get("snoozed") or "{}")
    except ValueError:
        return []
    today = at.astimezone(config.TZ).date().isoformat()
    keys = data.get("keys") if isinstance(data, dict) and data.get("date") == today else None
    return [k for k in keys if isinstance(k, str)] if isinstance(keys, list) else []


def _extras(store: Store, at: datetime) -> dict[str, Any]:
    return {"done": list(done_texts(store, at)), "week_done": week_done(store, at), "snoozed": snoozed(store, at)}


def _app_snooze(body: dict[str, Any], store: Store | None, at: datetime) -> Response:
    """Swipe left in «Не забыть»: hide the item for the rest of today (or bring it back)."""
    text, on = body.get("text"), body.get("snooze", True)
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_TICK or not isinstance(on, bool):
        return Response(400, {"error": "bad request"})
    store = store or default_store()
    keys = [k for k in snoozed(store, at) if k != _key(text)]
    if on:
        keys = [_key(text)] + keys
    today = at.astimezone(config.TZ).date().isoformat()
    store.set("snoozed", json.dumps({"date": today, "keys": keys[:SNOOZE_MAX]}, ensure_ascii=False))
    return Response(200, _extras(store, at))


def _app_tick(body: dict[str, Any], store: Store | None, at: datetime) -> Response:
    """A tick in «Не забыть»: saved as a done note the bot sees, or taken back."""
    from .ai.memory import NoteError, Notes

    text, on = body.get("text"), body.get("done")
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_TICK or not isinstance(on, bool):
        return Response(400, {"error": "bad request"})
    store = store or default_store()
    notes = Notes(store)
    try:
        if on:
            notes.add("done", text, at)
        else:
            key = " ".join(text.split()).lower()
            for n in notes.all(at):
                if n.kind == "done" and n.text.lower() == key:
                    notes.remove(n.id)
    except NoteError:
        return Response(400, {"error": "bad request"})
    return Response(200, _extras(store, at))


@dataclass(frozen=True)
class Response:
    status: int
    body: dict[str, Any]


def _same(a: str | None, b: str | None) -> bool:
    return bool(a) and bool(b) and hmac.compare_digest(a.encode(), b.encode())  # type: ignore[union-attr]


def _proactive_tg(settings: Any) -> TelegramClient:
    """A Telegram client for messages the bot sends on its own; it remembers them for the chat agent."""
    from .ai.memory import Outbox

    outbox = Outbox(default_store())
    return TelegramClient(settings.telegram_token, app_url=config.app_url(), on_sent=outbox.note)


def handle_cron(
    authorization: str | None,
    *,
    cron_secret: str | None = None,
    store: Store | None = None,
    build: Callable[[datetime], str] | None = None,
    send: Callable[[str], None] | None = None,
    now: datetime | None = None,
) -> Response:
    secret = cron_secret if cron_secret is not None else config.get_secret("CRON_SECRET", required=False)
    if not secret:
        return Response(500, {"error": "CRON_SECRET not configured"})
    if not _same(authorization, f"Bearer {secret}"):
        return Response(401, {"error": "unauthorized"})
    store = store or default_store()
    if build is None:
        build = _morning
    if send is None:
        settings = config.telegram_settings()
        tg = _proactive_tg(settings)
        send = lambda msg: tg.send_summary(settings.chat_id, getattr(msg, "html", msg), getattr(msg, "buttons", None))  # noqa: E731
    try:
        status = run_scheduled(store, build, send, now or datetime.now(config.TZ))
    except Exception as exc:  # noqa: BLE001
        log.warning("morning send failed (%s)", type(exc).__name__)
        return Response(500, {"status": "failed"})
    return Response(200, {"status": status})


def handle_remind(
    authorization: str | None,
    *,
    cron_secret: str | None = None,
    run: Callable[[], str] | None = None,
) -> Response:
    """Daytime cron: ping about urgent new mail. Same secret as the morning cron."""
    secret = cron_secret if cron_secret is not None else config.get_secret("CRON_SECRET", required=False)
    if not secret:
        return Response(500, {"error": "CRON_SECRET not configured"})
    if not _same(authorization, f"Bearer {secret}"):
        return Response(401, {"error": "unauthorized"})
    if run is None:
        run = _default_remind
    try:
        return Response(200, {"status": run()})
    except Exception as exc:  # noqa: BLE001
        log.warning("reminders failed (%s)", type(exc).__name__)
        return Response(500, {"status": "failed"})


def _default_remind() -> str:
    from .ai.client import make_client
    from .ai.reminders import default_fetch_mail, run_reminders

    settings = config.telegram_settings()
    tg = _proactive_tg(settings)
    return run_reminders(
        default_store(), default_fetch_mail, make_client(),
        lambda text: tg.send_message(settings.chat_id, text), datetime.now(config.TZ),
    )


def handle_tick(
    authorization: str | None,
    *,
    cron_secret: str | None = None,
    run: Callable[[], str] | None = None,
) -> Response:
    """Every 5 minutes: send due reminders; once an hour also look for trains in the calendar."""
    secret = cron_secret if cron_secret is not None else config.get_secret("CRON_SECRET", required=False)
    if not secret:
        return Response(500, {"error": "CRON_SECRET not configured"})
    if not _same(authorization, f"Bearer {secret}"):
        return Response(401, {"error": "unauthorized"})
    try:
        return Response(200, {"status": (run or _default_tick)()})
    except Exception as exc:  # noqa: BLE001
        log.warning("tick failed (%s)", type(exc).__name__)
        return Response(500, {"status": "failed"})


def _default_tick() -> str:
    from .my_reminders import run_tick

    settings = config.telegram_settings()
    tg = _proactive_tg(settings)
    now = datetime.now(config.TZ)

    def events() -> tuple:
        specs = [spec for spec in default_specs() if spec.field == "events"]
        data = collect(specs, now)
        return data.events or ()

    return run_tick(
        default_store(), lambda text, rows: tg.send_message(settings.chat_id, text, buttons=rows), now, events
    )


def handle_task(
    authorization: str | None,
    raw_body: bytes,
    *,
    cron_secret: str | None = None,
    run: Callable[[str], str] | None = None,
) -> Response:
    """Runs one big task to the end. Called by kick() with the cron secret, never by the browser."""
    secret = cron_secret if cron_secret is not None else config.get_secret("CRON_SECRET", required=False)
    if not secret:
        return Response(500, {"error": "CRON_SECRET not configured"})
    if not _same(authorization, f"Bearer {secret}"):
        return Response(401, {"error": "unauthorized"})
    try:
        body = json.loads(raw_body or b"{}")
        task_id = body.get("id") if isinstance(body, dict) else None
    except ValueError:
        task_id = None
    if not isinstance(task_id, str):
        return Response(400, {"error": "bad request"})
    try:
        return Response(200, {"status": (run or _default_run_task)(task_id)})
    except Exception as exc:  # noqa: BLE001
        log.warning("task run failed (%s)", type(exc).__name__)
        return Response(500, {"status": "failed"})


def _default_run_task(task_id: str) -> str:
    from .ai.client import AiUnavailable, make_client
    from .ai.deep import default_deepbox, run_task
    from .ai.tasks import Task, Tasks, run_one, task_link
    from .ai.tools import default_toolbox
    from .sanitize import esc

    settings = config.telegram_settings()
    tg = _proactive_tg(settings)
    now = lambda: datetime.now(config.TZ)  # noqa: E731
    client = make_client(timeout=300.0)

    def work(goal: str, progress: Callable[[str], None]) -> str:
        if client is None:
            raise AiUnavailable("no key")
        return run_task(goal, default_deepbox(default_toolbox(now)), client, progress)

    def notify(task: Task) -> None:
        goal = esc(task.goal[:120])
        if task.status == "done":
            tg.send_with_app_link(settings.chat_id, f"✅ <b>Готово:</b> {goal}", "📄 Открыть результат", task_link(task.id))
        else:
            tg.send_message(settings.chat_id, f"❌ Не вышло с задачей: {goal}\nПопробуй ещё раз чуть позже.")

    return run_one(Tasks(default_store()), task_id, work, notify, now)


def handle_webhook(
    secret_header: str | None,
    raw_body: bytes,
    *,
    webhook_secret: str | None = None,
    ctx: BotContext | None = None,
    store: Store | None = None,
) -> Response:
    secret = webhook_secret if webhook_secret is not None else config.get_secret(
        "TELEGRAM_WEBHOOK_SECRET", required=False
    )
    if not secret or not _same(secret_header, secret):
        return Response(401, {"error": "unauthorized"})
    if len(raw_body) > MAX_UPDATE_BYTES:
        return Response(200, {"ok": True})
    try:
        update = json.loads(raw_body)
    except ValueError:
        return Response(200, {"ok": True})
    if not isinstance(update, dict):
        return Response(200, {"ok": True})
    if ctx is None:
        store = store or default_store()
        ctx = _default_ctx(store)
    if store is not None and isinstance(update.get("update_id"), int):
        if not store.set_nx(f"upd:{update['update_id']}", "1", UPDATE_SEEN_TTL):
            return Response(200, {"ok": True})
    try:
        handle_update(update, ctx)
    except Exception as exc:  # noqa: BLE001 - always 200, or Telegram retries forever
        log.warning("update failed (%s)", type(exc).__name__)
    return Response(200, {"ok": True})


def make_task_starter(store: Store, now: Callable[[], datetime]) -> Callable[[str], str]:
    """goal -> reply text. Creates the task and starts /api/task in the background."""
    from .ai.tasks import TaskLimit, Tasks, kick

    def start(goal: str) -> str:
        try:
            task = Tasks(store).create(goal, now())
        except TaskLimit as exc:
            return str(exc)
        kick(task.id)
        return ("Взялся. Это на пару минут: читаю письма учителей, календарь и школьный Drive. "
                "Пришлю ссылку, как закончу.")

    return start


def _default_ctx(store: Store) -> BotContext:
    from dataclasses import replace as dc_replace

    from .ai.chat import ChatMemory, make_asker
    from .ai.client import make_client
    from .ai.memory import Notes
    from .ai.tools import default_toolbox
    from .cards.build import default_card_data, make_card
    from .my_reminders import Reminders, list_text

    settings = config.telegram_settings()
    now = lambda: datetime.now(config.TZ)  # noqa: E731
    client = make_client()
    starter = make_task_starter(store, now) if client else None
    reminders = Reminders(store)
    box = dc_replace(default_toolbox(now), start_task=starter, reminders=reminders, notes=Notes(store))
    ask = make_asker(store, settings.chat_id, box, client) if client else None
    cards = default_card_data(now, box.calendar, lambda: [(r.when, r.text) for r in reminders.all()])
    return BotContext(
        owner_chat_id=settings.chat_id,
        tg=TelegramClient(settings.telegram_token, app_url=config.app_url()),
        build_summary=_morning,
        now=now,
        ask=ask,
        forget=ChatMemory(store, settings.chat_id).clear,
        start_task=starter,
        reminders=lambda: list_text(reminders.all(), now()),
        card=lambda spec: make_card(spec, cards),
    )


def write_response(handler: Any, resp: Response) -> None:
    """Write a Response through a BaseHTTPRequestHandler."""
    payload = json.dumps(resp.body, ensure_ascii=False).encode()
    handler.send_response(resp.status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", str(len(payload)))
    handler.end_headers()
    handler.wfile.write(payload)


MAX_APP_BODY = 32768  # initData + a question + up to 4 short turns


def handle_app(
    raw_body: bytes,
    *,
    bot_token: str | None = None,
    owner_id: int | None = None,
    build: Callable[[datetime], dict[str, Any]] | None = None,
    brief: Callable[[datetime], dict[str, Any]] | None = None,
    answer: Callable[[str, tuple[Any, ...]], str] | None = None,
    tasks_store: Store | None = None,
    now: datetime | None = None,
    letter: Callable[[str, str], dict[str, Any]] | None = None,
) -> Response:
    """Dashboard data for the Mini App. Only Telegram-signed requests from the owner get it.

    mode "summary" (default): the rule-based dashboard, fast.
    mode "brief": the AI triage, loaded after the page is already on screen.
    mode "ask": one chat question; the page keeps the conversation and sends the last turns back.
    """
    if len(raw_body) > MAX_APP_BODY:
        return Response(413, {"error": "too large"})
    try:
        body = json.loads(raw_body or b"{}")
        init_data = body.get("initData", "") if isinstance(body, dict) else ""
    except ValueError:
        return Response(400, {"error": "bad request"})
    if bot_token is None or owner_id is None:
        settings = config.telegram_settings()
        bot_token, owner_id = settings.telegram_token, settings.chat_id
    user = verify_init_data(init_data if isinstance(init_data, str) else "", bot_token)
    if not user or user.get("id") != owner_id:
        return Response(403, {"error": "forbidden"})
    mode = body.get("mode", "summary")
    at = now or datetime.now(config.TZ)
    if mode == "wardrobe_seed":
        path = Path(__file__).with_name("private") / "wardrobe.json"
        try:
            return Response(200, json.loads(path.read_text(encoding="utf-8")))
        except FileNotFoundError:
            return Response(404, {"error": "catalog unavailable"})
    if mode == "ask":
        return _app_ask(body, answer)
    if mode in ("tasks", "task", "task_start"):
        return _app_tasks(mode, body, tasks_store, at)
    if mode == "brief":
        return _app_brief(at, brief)
    if mode == "letter":
        return _app_letter(body, letter)
    if mode == "tick":
        return _app_tick(body, tasks_store, at)
    if mode == "snooze":
        return _app_snooze(body, tasks_store, at)
    live = build is None
    if build is None:
        build = lambda at: to_payload(collect(default_specs(), at))  # noqa: E731
    try:
        payload = build(at)
        store = tasks_store if tasks_store is not None else (default_store() if live else None)
        if isinstance(payload, dict) and store is not None:
            payload = {**payload, **_extras(store, at)}  # ticks made here or in the chat, snoozed items
        return Response(200, payload)
    except Exception as exc:  # noqa: BLE001
        log.warning("dashboard build failed (%s)", type(exc).__name__)
        return Response(500, {"error": "failed"})


def _app_letter(body: dict[str, Any], letter: Callable[[str, str], dict[str, Any]] | None) -> Response:
    """One letter in full for the owner: plain masked text, Authenticator refused. Never goes to an AI."""
    from .sources.deep import NotAllowed, owner_letter
    from .sources.google import default_client

    acct, message_id = body.get("acct"), body.get("id")
    if not isinstance(acct, str) or acct not in config.GOOGLE_ACCOUNTS or not isinstance(message_id, str):
        return Response(400, {"error": "bad request"})
    read = letter or (lambda a, m: owner_letter(default_client(a), m))
    try:
        return Response(200, {"letter": read(acct, message_id)})
    except NotAllowed:
        return Response(403, {"error": "closed"})
    except Exception as exc:  # noqa: BLE001
        log.warning("letter failed (%s)", type(exc).__name__)
        return Response(502, {"error": "failed"})


def _app_tasks(mode: str, body: dict[str, Any], store: Store | None, at: datetime) -> Response:
    from .ai.client import make_client
    from .ai.tasks import MAX_GOAL, TaskLimit, Tasks, kick

    store = store or default_store()
    tasks = Tasks(store)
    if mode == "tasks":
        return Response(200, {"tasks": [t.summary() for t in tasks.recent()]})
    if mode == "task":
        task_id = body.get("id")
        task = tasks.get(task_id) if isinstance(task_id, str) else None
        return Response(200, {"task": task.__dict__}) if task else Response(404, {"error": "not found"})
    goal = body.get("goal")
    if not isinstance(goal, str) or len(goal) > MAX_GOAL:
        return Response(400, {"error": "bad request"})
    if make_client() is None:
        return Response(200, {"ai": "off"})
    try:
        task = tasks.create(goal, at)
    except TaskLimit as exc:
        return Response(200, {"ai": "on", "error": str(exc)})
    kick(task.id)
    return Response(200, {"ai": "on", "task": task.summary()})


def _app_brief(at: datetime, brief: Callable[[datetime], dict[str, Any]] | None) -> Response:
    from .ai.client import make_client

    if brief is None:
        client = make_client()
        if client is None:
            return Response(200, {"ai": "off"})
        brief = lambda when: _cached_brief(when, client)  # noqa: E731
    try:
        return Response(200, brief(at))
    except Exception as exc:  # noqa: BLE001
        log.warning("brief failed (%s)", type(exc).__name__)
        return Response(200, {"ai": "down"})


EVENING_HOUR = 16  # same as the triage prompt: after this the brief is about the evening and tomorrow
BRIEF_TTL = 30 * 60  # opening the dashboard again soon reuses the brief instead of paying for a new one


def _cached_brief(at: datetime, client: Any) -> dict[str, Any]:
    store = default_store()
    done = done_texts(store, at)
    local = at.astimezone(config.TZ)
    # A tick or "сделал" changes the key, so the brief never repeats what is already done;
    # the evening gets its own brief instead of the morning one.
    marks = hashlib.sha256("\n".join(done).encode()).hexdigest()[:10]
    key = f"brief:{local:%Y-%m-%d}:{'pm' if local.hour >= EVENING_HOUR else 'am'}:{marks}"
    cached = store.get(key)
    if cached:
        try:
            return json.loads(cached)
        except ValueError:
            pass
    result = brief_payload(add_triage(collect(default_specs(), at), client, done))
    if result.get("ai") == "on":
        store.set_ex(key, json.dumps(result, ensure_ascii=False), BRIEF_TTL)
    return result


def brief_payload(data: Any) -> dict[str, Any]:
    triage = data.triage
    if triage is None:
        return {"ai": "down" if data.ai_down else "off"}
    return {
        "ai": "on",
        "brief": triage.brief,
        "today": list(triage.today),
        "week": list(triage.week),
        "priority": {k: v for k, v in triage.priority.items() if v != "fyi"},
    }


MAX_CLIENT_TURNS = 4


def parse_history(raw: Any) -> tuple[Any, ...] | None:
    """The page sends back the last turns; never trust their size or shape."""
    from .ai.agent import MAX_QUESTION, Turn

    if raw is None:
        return ()
    if not isinstance(raw, list) or len(raw) > MAX_CLIENT_TURNS:
        return None
    turns = []
    for t in raw:
        if not isinstance(t, dict) or not isinstance(t.get("q"), str) or not isinstance(t.get("a"), str):
            return None
        turns.append(Turn(t["q"][:MAX_QUESTION], t["a"][:2000]))
    return tuple(turns)


def _app_ask(body: dict[str, Any], answer: Callable[[str, tuple[Any, ...]], str] | None) -> Response:
    from .ai.agent import MAX_QUESTION
    from .ai.client import AiUnavailable

    question = body.get("question")
    history = parse_history(body.get("history"))
    if not isinstance(question, str) or not question.strip() or len(question) > MAX_QUESTION or history is None:
        return Response(400, {"error": "bad request"})
    if answer is None:
        from .ai.agent import ask
        from .ai.client import make_client
        from .ai.tools import default_toolbox

        client = make_client()
        if client is None:
            return Response(200, {"ai": "off"})
        from dataclasses import replace as dc_replace

        from .ai.memory import Notes, Outbox, context_text
        from .my_reminders import Reminders

        store = default_store()
        now = lambda: datetime.now(config.TZ)  # noqa: E731
        box = dc_replace(default_toolbox(now), reminders=Reminders(store), notes=Notes(store))
        answer = lambda q, h: ask(q, h, box, client, context=context_text(now(), Outbox(store), box.notes))  # noqa: E731
    from .cards.build import take_card
    from .links import take_markers

    try:
        text, rows = take_markers(take_card(answer(question, history))[0])
        return Response(200, {"ai": "on", "answer": text, "links": [b for row in rows for b in row]})
    except AiUnavailable:
        return Response(200, {"ai": "down"})
    except Exception as exc:  # noqa: BLE001
        log.warning("ask failed (%s)", type(exc).__name__)
        return Response(200, {"ai": "down"})
