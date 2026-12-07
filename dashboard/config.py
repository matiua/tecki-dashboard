"""Settings and secrets.

Lookup order for every secret: process environment (Vercel) -> local .env ->
macOS Keychain (service "personal-dashboard", account = variable name).
Secret values are never logged or printed.
"""
from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT_ROOT / ".env"
KEYCHAIN_SERVICE = "personal-dashboard"

TZ = ZoneInfo("Europe/London")
SEND_HOUR, SEND_MINUTE = 6, 50
DEADLINE_WINDOW_DAYS = 14
MAIL_WINDOW_HOURS = 24
TODAY_MAX_ACTIONS = 5

def _env_list(name: str, default: str) -> tuple[str, ...]:
    return tuple(x.strip() for x in os.environ.get(name, default).split(",") if x.strip())


# Who and where. Everything personal comes from the environment; the defaults are placeholders.
SCHOOL_NAME = os.environ.get("SCHOOL_NAME", "Example College")
SCHOOL_DOMAIN = os.environ.get("SCHOOL_DOMAIN", "school.example.org")
SCHOOL_ADDRESSES = _env_list("SCHOOL_ADDRESSES", f"student@{SCHOOL_DOMAIN}")
PERSONAL_EMAIL = os.environ.get("PERSONAL_EMAIL", "me@example.com")
HOME_PLACE = os.environ.get("HOME_PLACE", "York")
HOME_COORDS = (float(os.environ.get("HOME_LAT", "53.96")), float(os.environ.get("HOME_LON", "-1.08")))
# Town name (regex) -> National Rail code of the station the student leaves from.
HOME_STATION = (os.environ.get("HOME_STATION_PATTERN", "york"), os.environ.get("HOME_STATION_CODE", "YRK"))


def personalize(text: str) -> str:
    """Fill the school and town placeholders used in the AI prompts."""
    return (text.replace("%SCHOOL%", SCHOOL_NAME).replace("%DOMAIN%", SCHOOL_DOMAIN)
            .replace("%PLACE%", HOME_PLACE))


SKIP_LABEL = "Authenticator"
# Which Google account a link should open in (Gmail and Classroom buttons in the owner's own chat).
ACCOUNT_EMAILS = {"personal": PERSONAL_EMAIL, "school": SCHOOL_ADDRESSES[0]}

# Google accounts: name -> (refresh-token variable, login hint for the sign-in script).
# "personal" holds Urgent/Family and forwarded school mail; "school" is the school mailbox itself.
GOOGLE_ACCOUNTS = {
    "personal": ("GOOGLE_REFRESH_TOKEN", None),
    "school": ("GOOGLE_REFRESH_TOKEN_SCHOOL", SCHOOL_ADDRESSES[0]),
}
PERSONAL_LABELS = ("Urgent", "Family")
COUNTED_LABELS = {"Payments": "Платежи", "Orders": "Заказы"}  # shown as a number only

# Public address of the deployment; the dashboard Mini App lives at <PUBLIC_URL>/app.
DEFAULT_PUBLIC_URL = "http://127.0.0.1:4317"


def app_url() -> str:
    base = os.environ.get("PUBLIC_URL") or DEFAULT_PUBLIC_URL
    return base.rstrip("/") + "/app"


class MissingSecret(RuntimeError):
    """Raised when a required secret is not configured (name only, no value)."""


def _read_env_file(path: Path = ENV_FILE) -> dict[str, str]:
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _read_keychain(name: str) -> str | None:
    if sys.platform != "darwin":
        return None
    try:
        out = subprocess.run(
            ["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", name, "-w"],
            capture_output=True, text=True, timeout=5, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    value = out.stdout.strip()
    return value if out.returncode == 0 and value else None


def get_secret(name: str, required: bool = True) -> str | None:
    value = os.environ.get(name) or _read_env_file().get(name) or _read_keychain(name)
    if not value and required:
        raise MissingSecret(f"Не задан секрет {name}")
    return value or None


@dataclass(frozen=True)
class Settings:
    telegram_token: str
    chat_id: int


def telegram_settings() -> Settings:
    token = get_secret("TELEGRAM_BOT_TOKEN")
    raw_chat = get_secret("TELEGRAM_CHAT_ID")
    try:
        chat_id = int(raw_chat)  # type: ignore[arg-type]
    except ValueError:
        raise MissingSecret("TELEGRAM_CHAT_ID должен быть числом") from None
    return Settings(telegram_token=token, chat_id=chat_id)  # type: ignore[arg-type]
