import pytest

from dashboard.http import HttpError, _safe_detail
from dashboard.telegram import TelegramClient

TOKEN = "123456:SECRET-TOKEN"


def test_errors_do_not_contain_token():
    def fetch(method, url, **kw):
        raise HttpError(401, _safe_detail(b'{"ok":false,"description":"Unauthorized"}'))

    with pytest.raises(HttpError) as info:
        TelegramClient(TOKEN, fetch=fetch).send_message(1, "hi")
    assert TOKEN not in str(info.value) and "Unauthorized" in str(info.value)


def test_send_message_splits_and_uses_html():
    calls = []
    tg = TelegramClient(TOKEN, fetch=lambda m, u, **kw: calls.append(kw["json_body"]) or {"ok": True})
    tg.send_message(5, ("a" * 3000 + "\n\n") * 3)
    assert len(calls) == 3
    assert all(c["parse_mode"] == "HTML" and c["chat_id"] == 5 for c in calls)


def test_summary_gets_app_button_on_last_chunk_only():
    calls = []
    tg = TelegramClient("T", fetch=lambda *a, **k: calls.append(k["json_body"]) or {"ok": True}, app_url="https://x/app")
    tg.send_summary(1, "a\n\n" + "b" * 4095)
    assert len(calls) == 2
    assert "reply_markup" not in calls[0]
    assert calls[1]["reply_markup"]["inline_keyboard"][0][0]["web_app"] == {"url": "https://x/app"}


def test_plain_message_has_no_button():
    calls = []
    TelegramClient("T", fetch=lambda *a, **k: calls.append(k["json_body"]) or {}, app_url="https://x/app").send_message(1, "hi")
    assert "reply_markup" not in calls[0]
