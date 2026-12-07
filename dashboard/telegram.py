"""Minimal Telegram Bot API client. The token lives only in request URLs,
and HttpError never carries the URL, so it cannot leak into logs."""
from __future__ import annotations

import json
import secrets
from typing import Any, Callable

from .http import request_bytes, request_json
from .render import split_message

API = "https://api.telegram.org"
QUICK_QUESTIONS = (("Что сегодня?", "Что завтра?"), ("Что сдать?", "Погода"), ("Сводка", "Напоминания"))
QUICK_KEYBOARD = {
    "keyboard": [[{"text": t} for t in row] for row in QUICK_QUESTIONS],
    "is_persistent": True,
    "resize_keyboard": True,
    "input_field_placeholder": "Спроси или скинь фото задания",
}


def multipart(fields: dict[str, str], file_field: str, filename: str, mime: str, data: bytes, boundary: str) -> bytes:
    parts = []
    for name, value in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'
        f"Content-Type: {mime}\r\n\r\n".encode() + data + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts)


class TelegramClient:
    def __init__(
        self,
        token: str,
        fetch: Callable[..., Any] = request_json,
        app_url: str | None = None,
        download: Callable[..., bytes] = request_bytes,
        on_sent: Callable[[str], None] | None = None,
    ):
        self._token = token
        self._fetch = fetch
        self._download = download
        self._app_url = app_url
        self._on_sent = on_sent  # remembers what the bot sent on its own (see ai.memory.Outbox)

    def _noted(self, html_text: str) -> None:
        if self._on_sent is None or not html_text:
            return
        try:
            self._on_sent(html_text)
        except Exception:  # noqa: BLE001 - remembering must never block sending
            pass

    def _call(self, method: str, **payload: Any) -> Any:
        resp = self._fetch("POST", f"{API}/bot{self._token}/{method}", json_body=payload)
        return resp.get("result") if isinstance(resp, dict) else None

    def send_message(
        self,
        chat_id: int,
        html_text: str,
        with_app_button: bool = False,
        buttons: list[list[dict[str, str]]] | None = None,
        keyboard: bool = False,
    ) -> None:
        """buttons: rows of URL buttons under the last part; keyboard: show the quick-question keyboard."""
        self._noted(html_text)
        chunks = split_message(html_text)
        rows = list(buttons or [])
        if with_app_button and self._app_url:
            rows.append([{"text": "📊 Дашборд", "web_app": {"url": self._app_url}}])
        for i, chunk in enumerate(chunks):
            extra: dict[str, Any] = {}
            if i == len(chunks) - 1 and rows:
                extra["reply_markup"] = {"inline_keyboard": rows}
            elif i == len(chunks) - 1 and keyboard:
                extra["reply_markup"] = QUICK_KEYBOARD
            self._call(
                "sendMessage",
                chat_id=chat_id,
                text=chunk,
                parse_mode="HTML",
                link_preview_options={"is_disabled": True},
                **extra,
            )

    def send_photo(self, chat_id: int, png: bytes, caption_html: str = "",
                   buttons: list[list[dict[str, str]]] | None = None) -> None:
        """A card picture; the caption (Telegram HTML, up to 1024 chars) and URL buttons go under it."""
        self._noted(caption_html)
        fields: dict[str, str] = {"chat_id": str(chat_id)}
        if caption_html:
            fields.update(caption=caption_html, parse_mode="HTML")
        if buttons:
            fields["reply_markup"] = json.dumps({"inline_keyboard": buttons})
        boundary = "pd" + secrets.token_hex(12)
        body = multipart(fields, "photo", "card.png", "image/png", png, boundary)
        self._fetch(
            "POST", f"{API}/bot{self._token}/sendPhoto",
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}, raw_body=body,
        )

    def send_with_app_link(self, chat_id: int, html_text: str, button: str, url: str) -> None:
        """A short message whose button opens a page of the dashboard (for example a task report)."""
        self._noted(html_text)
        self._call(
            "sendMessage",
            chat_id=chat_id,
            text=html_text,
            parse_mode="HTML",
            link_preview_options={"is_disabled": True},
            reply_markup={"inline_keyboard": [[{"text": button, "web_app": {"url": url}}]]},
        )

    def send_typing(self, chat_id: int) -> None:
        try:
            self._call("sendChatAction", chat_id=chat_id, action="typing")
        except Exception:  # noqa: BLE001 - only a hint for the user, never worth failing over
            pass

    def send_summary(self, chat_id: int, html_text: str, buttons: list[list[dict[str, str]]] | None = None) -> None:
        """The morning summary, with its buttons and one that opens the dashboard Mini App."""
        self.send_message(chat_id, html_text, with_app_button=True, buttons=buttons)

    def get_file(self, file_id: str, max_bytes: int) -> bytes:
        """Downloads a file the owner sent (a photo). Raises ValueError if it is too big."""
        info = self._call("getFile", file_id=file_id) or {}
        path = info.get("file_path")
        if not isinstance(path, str) or int(info.get("file_size") or 0) > max_bytes:
            raise ValueError("file unavailable or too big")
        data = self._download("GET", f"{API}/file/bot{self._token}/{path}")
        if len(data) > max_bytes:
            raise ValueError("file too big")
        return data

    def set_menu_button(self, chat_id: int) -> None:
        if self._app_url:
            self._call(
                "setChatMenuButton",
                chat_id=chat_id,
                menu_button={"type": "web_app", "text": "Дашборд", "web_app": {"url": self._app_url}},
            )

    def set_webhook(self, url: str, secret: str) -> None:
        self._call(
            "setWebhook",
            url=url,
            secret_token=secret,
            allowed_updates=["message"],
            drop_pending_updates=True,
        )
        self._call(
            "setMyCommands",
            commands=[
                {"command": "today", "description": "Сводка сейчас"},
                {"command": "new", "description": "Начать разговор заново"},
                {"command": "reminders", "description": "Мои напоминания"},
                {"command": "weather", "description": "Погода"},
                {"command": "help", "description": "Помощь"},
            ],
        )
