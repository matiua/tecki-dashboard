"""Copy secrets from Keychain/.env into Vercel env (production) via stdin; nothing is printed.

    python scripts/push_env.py            # all known variables that are set locally
"""
from __future__ import annotations

import argparse
import subprocess

from _secrets import ROOT, get_secret

NAMES = (
    "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "TELEGRAM_WEBHOOK_SECRET", "CRON_SECRET",
    "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN", "GOOGLE_REFRESH_TOKEN_SCHOOL", "GOOGLE_CALENDAR_IDS", "GOOGLE_REFRESH_TOKEN_CLASSROOM",
    "ANTHROPIC_API_KEY",
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("names", nargs="*", metavar="NAME")
    names = parser.parse_args().names or NAMES
    if any(name not in NAMES for name in names):
        parser.error("Unknown environment variable")
    failed = False
    for name in names:
        value = get_secret(name, required=False)
        if not value:
            print(f"{name}: не задан локально, пропускаю")
            continue
        added = subprocess.run(
            ["npx", "vercel", "env", "add", name, "production", "--force", "--sensitive"],
            cwd=ROOT, input=value, capture_output=True, text=True, check=False,
        )
        failed = failed or added.returncode != 0
        print(f"{name}: {'загружен' if added.returncode == 0 else 'ОШИБКА, проверьте vercel login / vercel link'}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
