"""Local preview of the dashboard with demo data and a stand-in for Telegram (no Google, no Claude).

Run: .venv/bin/python scripts/preview_dashboard.py 4317, then open http://127.0.0.1:4317/app (?theme=dark).
"""
import json
import os
import sys
from dataclasses import replace
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from dashboard import config  # noqa: E402
from dashboard.fakes import fake_specs  # noqa: E402
from dashboard.models import Event, HourWx, Weather  # noqa: E402
from dashboard.payload import to_payload  # noqa: E402
from dashboard.summary import collect  # noqa: E402

STUB = """window.Telegram = { WebApp: {
  initData: "demo",
  colorScheme: new URLSearchParams(location.search).get("theme") || "light",
  ready() {}, expand() {}, onEvent() {}, setHeaderColor() {}, setBackgroundColor() {},
  HapticFeedback: { selectionChanged() {} },
  BackButton: { show() {}, hide() {}, onClick() {} },
  openLink(u) { console.log("openLink", u); },
} };"""


AT = {"h": 11, "m": 20, "sky": "rain"}


def hours(code: int) -> tuple:
    return tuple(HourWx(h, 5 + (h % 24 - 6) / 3 if 6 <= h <= 15 else 6 - abs(h - 15) / 4, 80 if code == 61 and 13 <= h <= 15 else 5,
                        code, d, not 8 <= h < 16) for d in (0, 1) for h in range(24))


def payload():
    now = datetime(2026, 12, 4, AT["h"], AT["m"], tzinfo=config.TZ)
    code = {"rain": 61, "cloud": 3, "sun": 0}.get(AT["sky"], 61)
    data = collect(fake_specs(), now)
    extra = (
        Event("Football practice", datetime(2026, 12, 4, 16, 15, tzinfo=config.TZ)),
        Event("Train to London Kings Cross", datetime(2026, 12, 5, 7, 47, tzinfo=config.TZ)),
    )
    data = replace(data, events=tuple(sorted(data.events + extra, key=lambda e: (e.day, str(e.start)))),
                   weather=Weather(6, 10, code, rain_hours=(13, 14, 15) if code == 61 else (), wind_max=34,
                                   hours=hours(code)))
    return to_payload(data)


class H(BaseHTTPRequestHandler):
    def _send(self, body, ctype, code=200):
        raw = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        path, _, query = self.path.partition("?")
        if path in ("/", "/app", "/app/"):
            from urllib.parse import parse_qs
            q = parse_qs(query)
            if "at" in q:
                AT["h"], AT["m"] = (int(x) for x in q["at"][0].split(":"))
            if "sky" in q:
                AT["sky"] = q["sky"][0]
            html = (ROOT / "public/app/index.html").read_text()
            html = html.replace('<script src="https://telegram.org/js/telegram-web-app.js"></script>', '<script src="/stub.js"></script>')
            return self._send(html, "text/html; charset=utf-8")
        if path == "/stub.js":
            return self._send(STUB, "text/javascript")
        if path.startswith(("/app/art/", "/app/mascot/", "/app/icons3d/")) and path.endswith(".webp"):
            f = ROOT / "public" / path.lstrip("/")
            return self._send(f.read_bytes(), "image/webp") if f.is_file() else self._send("nf", "text/plain", 404)
        if path in ("/app/app.js", "/app/core.js", "/app/views.js", "/app/today.js", "/app/chat.js", "/app/companion.js", "/app/wardrobe.js", "/app/app.css"):
            ctype = "text/javascript" if path.endswith("js") else "text/css"
            return self._send((ROOT / "public" / path.lstrip("/")).read_text(), ctype + "; charset=utf-8")
        self._send("not found", "text/plain", 404)

    def do_POST(self):  # noqa: C901
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        mode = body.get("mode", "summary")
        if mode == "summary":
            out = {**payload(), **extras()}
        elif mode == "brief":
            out = {"ai": "on", "brief": "Спокойная пятница: главное начать задание по биологии и не забыть consent form к понедельнику.",
                   "today": ["Начать Natural selection (Biology HL)", "Отдать consent form Head of Year", "Повторить интегралы к Maths HL"],
                   "week": ["Черновик Physics IA до пт, 12 декабря"], "priority": {}}
        elif mode == "tasks":
            out = {"tasks": [{"id": "a1", "goal": "Найди в Drive всё по IA", "status": "done", "created": "2026-12-04T09:00:00+00:00", "finished": "2026-12-04T09:06:00+00:00", "step": ""}]}
        elif mode == "tick":
            key = " ".join(str(body.get("text", "")).split()).lower()
            DONE.discard(key)
            if body.get("done"):
                DONE.add(key)
            out = extras()
        elif mode == "snooze":
            key = " ".join(str(body.get("text", "")).split()).lower()
            SNOOZED.discard(key)
            if body.get("snooze", True):
                SNOOZED.add(key)
            out = extras()
        elif mode == "wardrobe_seed":  # local preview only: the private catalog never leaves 127.0.0.1
            f = ROOT / "dashboard/private/wardrobe.json"
            out = json.loads(f.read_text()) if f.is_file() else {"error": "catalog unavailable"}
        elif mode == "letter":  # demo text only: the preview never opens real mail
            out = {"letter": {"from": "Mr Smith", "subject": "Physics IA: submit draft by Friday", "date": "Fri, 4 Dec 2026 09:20:00 +0000",
                              "text": "Dear 13Z,\n\nPlease submit your draft methodology by Friday 12 Dec. Use the template on Classroom and keep it under 800 words.\n\nI will return comments within a week.\n\nBest wishes,\nMr Smith"}}
        elif mode == "ask":
            out = {"ai": "on", "answer": "Завтра в **07:47** поезд в Лондон.\n- Проверь билет\n- Собери вещи с вечера", "links": []}
        else:
            out = {}
        self._send(json.dumps(out, ensure_ascii=False), "application/json")

    def log_message(self, *a):
        pass


DONE: set[str] = set()
SNOOZED: set[str] = set()


def extras():
    return {"done": sorted(DONE), "week_done": 5 + len(DONE), "snoozed": sorted(SNOOZED)}

ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("PORT") or (sys.argv[1] if len(sys.argv) > 1 else 4317))), H).serve_forever()
