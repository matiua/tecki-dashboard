"""Read-only access for big tasks: full text of school letters and files in the school Drive.

Used by the long-task agent and by the owner-only letter view in the Mini App. For the agent a letter's body is read only when the sender is the school
(the school domain) or Google Classroom; anything else stays subject + snippet only.
Authenticator mail is never opened. Text is masked (codes, card numbers) before it leaves here.
"""
from __future__ import annotations

import base64
import html
import re
from email.utils import parseaddr
from typing import Any

from .. import config
from ..sanitize import mask_sensitive
from .google import GoogleClient

GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
DRIVE = "https://www.googleapis.com/drive/v3"
LETTER_MAX = 8000
FILE_MAX = 15000
DRIVE_RESULTS = 20
SCHOOL_SENDER_DOMAINS = (config.SCHOOL_DOMAIN, "classroom.google.com")

_MESSAGE_ID = re.compile(r"^[0-9a-f]{8,32}$")
_FILE_ID = re.compile(r"^[A-Za-z0-9_-]{10,120}$")
_TAGS = re.compile(r"<(script|style)[^>]*>.*?</\1>|<[^>]+>", re.S | re.I)
_QUOTED = re.compile(r"\n(On .{5,200} wrote:|-----Original Message-----|From: .+\nSent: ).*", re.S)

EXPORTS = {
    "application/vnd.google-apps.document": "text/plain",
    "application/vnd.google-apps.presentation": "text/plain",
    "application/vnd.google-apps.spreadsheet": "text/csv",
}
PLAIN = ("text/plain", "text/csv", "text/markdown")


class NotAllowed(ValueError):
    """The agent asked for something it may not read; the message goes back to it as the tool error."""


def is_school_sender(raw_from: str) -> bool:
    _, addr = parseaddr(raw_from or "")
    domain = addr.lower().rpartition("@")[2]
    return any(domain == d or domain.endswith("." + d) for d in SCHOOL_SENDER_DOMAINS)


def _decode(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")


def _parts(payload: dict[str, Any]) -> list[dict[str, Any]]:
    out = [payload]
    for part in payload.get("parts", []) or []:
        out += _parts(part)
    return out


def body_text(payload: dict[str, Any]) -> str:
    """Plain text of a Gmail message: text/plain if there is one, otherwise HTML without tags."""
    parts = _parts(payload)
    for wanted in ("text/plain", "text/html"):
        texts = [_decode(p["body"]["data"]) for p in parts
                 if p.get("mimeType") == wanted and (p.get("body") or {}).get("data")]
        if texts:
            text = "\n".join(texts)
            if wanted == "text/html":
                text = html.unescape(_TAGS.sub(" ", text.replace("<br>", "\n").replace("</p>", "\n")))
            text = _QUOTED.sub("", text)  # drop the quoted earlier letters in a reply
            return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n\n", text)).strip()
    return ""


def clean_long(text: str, limit: int) -> str:
    text = mask_sensitive(text)
    return text if len(text) <= limit else text[:limit].rstrip() + "\n[…обрезано]"


def _open_letter(client: GoogleClient, message_id: str) -> tuple[dict[str, Any], dict[str, str]]:
    """The full message and its headers; refuses bad ids and Authenticator mail."""
    if not _MESSAGE_ID.match(message_id or ""):
        raise NotAllowed("Неверный id письма: возьми id из search_mail.")
    msg = client.get(f"{GMAIL}/messages/{message_id}", {"format": "full"}) or {}
    headers = {h.get("name", "").lower(): h.get("value", "") for h in msg.get("payload", {}).get("headers", [])}
    labels = client.get(f"{GMAIL}/labels") or {}
    skip = {lb["id"] for lb in labels.get("labels", []) if lb.get("name") == config.SKIP_LABEL}
    if skip.intersection(msg.get("labelIds", [])):
        raise NotAllowed("Это письмо закрыто (Authenticator). Не упоминай его.")
    return msg, headers


def _letter(msg: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
    name, addr = parseaddr(headers.get("from", ""))
    return {
        "from": mask_sensitive(name or addr),
        "subject": mask_sensitive(headers.get("subject", "")),
        "date": headers.get("date", ""),
        "text": clean_long(body_text(msg.get("payload", {})), LETTER_MAX),
    }


def owner_letter(client: GoogleClient, message_id: str) -> dict[str, Any]:
    """A letter for the owner's own eyes in the Mini App: any sender, plain masked text, never sent to an AI."""
    return _letter(*_open_letter(client, message_id))


def read_letter(client: GoogleClient, message_id: str) -> dict[str, Any]:
    msg, headers = _open_letter(client, message_id)
    if not is_school_sender(headers.get("from", "")):
        raise NotAllowed("Полный текст можно читать только у писем от школы и Classroom. Используй тему и отрывок.")
    return _letter(msg, headers)


def drive_query(text: str) -> str:
    words = [w.replace("\\", "\\\\").replace("'", "\\'") for w in text.split()][:8]
    terms = " and ".join(f"(name contains '{w}' or fullText contains '{w}')" for w in words)
    return f"({terms}) and trashed = false" if terms else "trashed = false"


def search_drive(client: GoogleClient, text: str) -> list[dict[str, Any]]:
    resp = client.get(f"{DRIVE}/files", {
        "q": drive_query(text),
        "pageSize": DRIVE_RESULTS,
        "fields": "files(id,name,mimeType,modifiedTime,owners(displayName),webViewLink)",
        "includeItemsFromAllDrives": "true",
        "supportsAllDrives": "true",
        "corpora": "allDrives",
    }) or {}
    return [
        {
            "id": f.get("id"),
            "name": mask_sensitive(f.get("name", "")),
            "type": f.get("mimeType", "").rpartition(".")[2].rpartition("/")[2],
            "modified": (f.get("modifiedTime") or "")[:10],
            "owner": ", ".join(o.get("displayName", "") for o in f.get("owners", []) or []),
            "link": f.get("webViewLink", ""),
        }
        for f in resp.get("files", [])
    ]


def read_drive_file(client: GoogleClient, file_id: str) -> dict[str, Any]:
    if not _FILE_ID.match(file_id or ""):
        raise NotAllowed("Неверный id файла: возьми id из search_drive.")
    meta = client.get(f"{DRIVE}/files/{file_id}", {
        "fields": "name,mimeType,size,webViewLink", "supportsAllDrives": "true"}) or {}
    mime = meta.get("mimeType", "")
    if mime in EXPORTS:
        raw = client.get(f"{DRIVE}/files/{file_id}/export", {"mimeType": EXPORTS[mime]})
    elif mime in PLAIN and int(meta.get("size") or 0) < 2_000_000:
        raw = client.get(f"{DRIVE}/files/{file_id}", {"alt": "media", "supportsAllDrives": "true"})
    else:
        raise NotAllowed(f"Файл «{meta.get('name', '')}» ({mime}) прочитать нельзя: работаю только с Google Docs, "
                         "Sheets, Slides и текстовыми файлами. Упомяни его по названию.")
    text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw or "")
    return {"name": meta.get("name", ""), "link": meta.get("webViewLink", ""), "text": clean_long(text, FILE_MAX)}
