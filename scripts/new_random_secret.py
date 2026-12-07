"""Generate CRON_SECRET and TELEGRAM_WEBHOOK_SECRET straight into the Keychain (not printed)."""
from __future__ import annotations

import secrets

from _secrets import save_to_keychain

for name in ("CRON_SECRET", "TELEGRAM_WEBHOOK_SECRET"):
    save_to_keychain(name, secrets.token_urlsafe(32))
    print(f"{name}: создан и сохранён в Связке ключей.")
