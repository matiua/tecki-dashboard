"""Point the bot at the Vercel deployment and register the command menu.

    python scripts/set_webhook.py https://personal-dashboard-xxx.vercel.app
"""
from __future__ import annotations

import sys

from _secrets import get_secret

from dashboard.telegram import TelegramClient


def main() -> int:
    if len(sys.argv) != 2 or not sys.argv[1].startswith("https://"):
        print("Использование: python scripts/set_webhook.py https://<ваш-проект>.vercel.app")
        return 2
    url = sys.argv[1].rstrip("/") + "/api/telegram"
    tg = TelegramClient(get_secret("TELEGRAM_BOT_TOKEN"), app_url=sys.argv[1].rstrip("/") + "/app")
    tg.set_webhook(url, get_secret("TELEGRAM_WEBHOOK_SECRET"))
    tg.set_menu_button(int(get_secret("TELEGRAM_CHAT_ID")))
    print("Webhook установлен:", url)
    print("Кнопка «Дашборд» включена.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
