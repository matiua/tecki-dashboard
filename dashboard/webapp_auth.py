"""Checks Telegram Mini App initData: proof that Telegram itself opened the page for this user.

https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any
from urllib.parse import parse_qsl

MAX_AGE_SECONDS = 24 * 3600
MAX_INIT_DATA = 4096


def verify_init_data(
    init_data: str, bot_token: str, now: float | None = None, max_age: int = MAX_AGE_SECONDS
) -> dict[str, Any] | None:
    """Return the Telegram user if the signature is valid and fresh, otherwise None."""
    if not init_data or not bot_token or len(init_data) > MAX_INIT_DATA:
        return None
    try:
        fields = dict(parse_qsl(init_data, keep_blank_values=True, strict_parsing=True))
    except ValueError:
        return None
    received = fields.pop("hash", "")
    check_string = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    if not received or not hmac.compare_digest(expected, received):
        return None
    try:
        auth_date = int(fields.get("auth_date", "0"))
        user = json.loads(fields.get("user", "null"))
    except ValueError:
        return None
    if (now if now is not None else time.time()) - auth_date > max_age:
        return None
    return user if isinstance(user, dict) else None
