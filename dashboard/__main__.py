"""Local CLI.

  python -m dashboard --dry-run          real sources, print to terminal, send nothing
  python -m dashboard --dry-run --fake   fake data only, no secrets needed
  python -m dashboard --send-now         send the summary to Telegram (does not count as the daily one)
"""
from __future__ import annotations

import argparse
import html
import logging
import re
import sys
from datetime import datetime

from . import config
from .fakes import fake_specs
from .summary import build_message, default_specs
from .telegram import TelegramClient


def to_terminal(message: str) -> str:
    return html.unescape(re.sub(r"</?(b|i|code)>", "", message))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dashboard")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="print the message, send nothing")
    mode.add_argument("--send-now", action="store_true", help="send the message to Telegram")
    parser.add_argument("--fake", action="store_true", help="use fake data (with --dry-run)")
    parser.add_argument("--html", action="store_true", help="print raw Telegram HTML")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    now = datetime.now(config.TZ)
    specs = fake_specs() if args.fake else default_specs()
    message = build_message(specs, now)

    if args.dry_run:
        sys.stdout.write((message.html if args.html else to_terminal(message.html)) + "\n")
        return 0
    settings = config.telegram_settings()
    TelegramClient(settings.telegram_token, app_url=config.app_url()).send_summary(settings.chat_id, message.html, message.buttons)
    sys.stdout.write("Отправлено.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
