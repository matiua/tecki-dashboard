"""Big tasks: stored in Redis, run in the background by /api/task, opened in the dashboard.

A task is created by the bot (/task or the chat agent) or by the dashboard, then /api/task is
called without waiting for it. Limits keep the cost predictable: one task at a time, a few a day.
"""
from __future__ import annotations

import json
import logging
import secrets
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from typing import Any, Callable

from .. import config
from ..http import _SSL
from ..store import Store

log = logging.getLogger("dashboard")

TASK_TTL = 30 * 24 * 3600
RUN_LOCK_TTL = 15 * 60
DAILY_LIMIT = 5
KEEP = 20
MAX_GOAL = 1000
STATUSES = ("queued", "running", "done", "failed")


@dataclass(frozen=True)
class Task:
    id: str
    goal: str
    status: str
    created: str
    step: str = ""
    report: str = ""
    finished: str = ""

    def summary(self) -> dict[str, Any]:
        """For the list: everything except the report itself."""
        data = asdict(self)
        data.pop("report")
        return data


class TaskLimit(Exception):
    """A task can't start now; the message is for the user."""


class Tasks:
    def __init__(self, store: Store):
        self._store = store

    def _key(self, task_id: str) -> str:
        return f"task:{task_id}"

    def get(self, task_id: str) -> Task | None:
        if not task_id.isalnum() or len(task_id) > 32:
            return None
        raw = self._store.get(self._key(task_id))
        try:
            data = json.loads(raw) if raw else None
            return Task(**data) if isinstance(data, dict) else None
        except (ValueError, TypeError):
            return None

    def save(self, task: Task) -> Task:
        self._store.set_ex(self._key(task.id), json.dumps(asdict(task), ensure_ascii=False), TASK_TTL)
        return task

    def recent(self) -> list[Task]:
        try:
            ids = json.loads(self._store.get("tasks:index") or "[]")
        except ValueError:
            ids = []
        found = [self.get(i) for i in ids if isinstance(i, str)]
        return [t for t in found if t is not None]

    def create(self, goal: str, now: datetime) -> Task:
        goal = " ".join(goal.split())[:MAX_GOAL]
        if len(goal) < 5:
            raise TaskLimit("Расскажи подробнее: что найти и что хочешь получить в итоге.")
        if any(t.status in ("queued", "running") for t in self.recent()):
            raise TaskLimit("Я ещё копаюсь в прошлой задаче. Дождись её, пришлю ссылку.")
        day_key = "tasks:day:" + now.astimezone(config.TZ).strftime("%Y-%m-%d")
        used = int(self._store.get(day_key) or 0)
        if used >= DAILY_LIMIT:
            raise TaskLimit(f"На сегодня все {DAILY_LIMIT} больших задач потрачены. Завтра можно снова.")
        self._store.set_ex(day_key, str(used + 1), 2 * 24 * 3600)
        task = self.save(Task(id=secrets.token_hex(6), goal=goal, status="queued", created=now.isoformat()))
        ids = [task.id] + [t.id for t in self.recent()]
        self._store.set_ex("tasks:index", json.dumps(ids[:KEEP]), TASK_TTL)
        return task

    def claim(self, task_id: str) -> Task | None:
        """Only one runner per task, even if the trigger fires twice."""
        task = self.get(task_id)
        if task is None or task.status != "queued":
            return None
        if not self._store.set_nx(f"task-run:{task_id}", "1", RUN_LOCK_TTL):
            return None
        return self.save(replace(task, status="running", step="Начинаю"))


def run_one(
    tasks: Tasks,
    task_id: str,
    work: Callable[[str, Callable[[str], None]], str],
    notify: Callable[[Task], None],
    now: Callable[[], datetime],
) -> str:
    task = tasks.claim(task_id)
    if task is None:
        return "skipped"
    current = [task]

    def progress(step: str) -> None:
        current[0] = tasks.save(replace(current[0], step=step[:120]))

    try:
        report = work(task.goal, progress)
        done = tasks.save(replace(current[0], status="done", step="", report=report, finished=now().isoformat()))
    except Exception as exc:  # noqa: BLE001 - the user sees "failed", details stay out of storage
        log.warning("task failed (%s)", type(exc).__name__)
        done = tasks.save(replace(current[0], status="failed", step="", finished=now().isoformat()))
    try:
        notify(done)
    except Exception as exc:  # noqa: BLE001
        log.warning("task notify failed (%s)", type(exc).__name__)
    return done.status


def kick(task_id: str) -> None:
    """Start /api/task for this task without waiting for it to finish."""
    secret = config.get_secret("CRON_SECRET", required=False) or ""
    base = config.app_url().rsplit("/app", 1)[0]
    req = urllib.request.Request(
        f"{base}/api/task",
        data=json.dumps({"id": task_id}).encode(),
        headers={"Authorization": f"Bearer {secret}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        urllib.request.urlopen(req, timeout=3, context=_SSL).close()
    except urllib.error.HTTPError as exc:
        log.warning("task kick rejected (HTTP %s)", exc.code)
    except (TimeoutError, urllib.error.URLError, OSError):
        pass  # expected: the task keeps running after we stop waiting


def task_link(task_id: str) -> str:
    return f"{config.app_url()}?task={task_id}"
