"""Vercel Cron target: GET /api/remind (Authorization: Bearer $CRON_SECRET). Urgent-mail pings."""
import logging
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

from dashboard.web import handle_remind, write_response  # noqa: E402


class handler(BaseHTTPRequestHandler):  # noqa: N801 - name required by Vercel
    def do_GET(self) -> None:
        write_response(self, handle_remind(self.headers.get("Authorization")))

    def log_message(self, *args) -> None:  # keep URLs and headers out of logs
        return
