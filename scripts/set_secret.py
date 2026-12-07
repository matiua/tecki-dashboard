"""Ask for a secret without echo and store it in the macOS Keychain.

    python scripts/set_secret.py TELEGRAM_BOT_TOKEN
"""
from __future__ import annotations

import getpass
import sys

from _secrets import save_to_keychain

ALLOWED = {
    "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "TELEGRAM_WEBHOOK_SECRET", "CRON_SECRET",
    "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN", "GOOGLE_REFRESH_TOKEN_SCHOOL", "GOOGLE_CALENDAR_IDS",
    "UPSTASH_REDIS_REST_URL", "UPSTASH_REDIS_REST_TOKEN", "ANTHROPIC_API_KEY",
}


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in ALLOWED:
        print("Использование: python scripts/set_secret.py ИМЯ\nДопустимые имена:", ", ".join(sorted(ALLOWED)))
        return 2
    name = sys.argv[1]
    value = getpass.getpass(f"{name} (ввод скрыт): ").strip()
    if not value:
        print("Пусто, ничего не сохранено.")
        return 1
    save_to_keychain(name, value)
    print(f"{name} сохранён в Связке ключей.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
