"""Telegram webhook: POST /api/telegram (X-Telegram-Bot-Api-Secret-Token is checked)."""
import logging
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

from dashboard.web import MAX_UPDATE_BYTES, Response, handle_webhook, write_response  # noqa: E402


class handler(BaseHTTPRequestHandler):  # noqa: N801 - name required by Vercel
    def do_POST(self) -> None:
        length = min(int(self.headers.get("Content-Length") or 0), MAX_UPDATE_BYTES + 1)
        body = self.rfile.read(length) if length > 0 else b""
        write_response(self, handle_webhook(self.headers.get("X-Telegram-Bot-Api-Secret-Token"), body))

    def do_GET(self) -> None:
        write_response(self, Response(405, {"error": "method not allowed"}))

    def log_message(self, *args) -> None:
        return
