"""Gmail, read-only, metadata only (sender, subject, Gmail's own snippet).

Message bodies are never downloaded. Nothing is sent, deleted, labelled or
marked: the client only issues GET requests.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from email.utils import getaddresses, parseaddr
from typing import Any

from .. import config
from ..models import MailDigest, MailItem
from ..sanitize import SNIPPET_MAX, SUBJECT_MAX, clean_mail_text
from .google import GoogleClient

API = "https://gmail.googleapis.com/gmail/v1/users/me"
LIST_LIMIT = 25
WORKERS = 8
SENDER_MAX = 40
HEADERS = ("From", "To", "Cc", "Delivered-To", "Subject")


def school_query() -> str:
    targets = [f"to:{addr}" for addr in config.SCHOOL_ADDRESSES]
    targets.append(f"from:{config.SCHOOL_DOMAIN}")
    return f"({' OR '.join(targets)}) newer_than:1d -label:{config.SKIP_LABEL}"


def personal_query() -> str:
    labels = " OR ".join(f"label:{name}" for name in config.PERSONAL_LABELS)
    return f"({labels}) newer_than:1d -label:{config.SKIP_LABEL}"


def is_school(headers: dict[str, str]) -> bool:
    _, sender = parseaddr(headers.get("from", ""))
    if sender.lower().endswith("@" + config.SCHOOL_DOMAIN):
        return True
    fields = [headers.get(name, "") for name in ("to", "cc", "delivered-to")]
    # parse each header separately: Python 3.13+ rejects the whole list if one is empty
    addresses = {addr.lower() for value in fields if value for _, addr in getaddresses([value])}
    return any(addr in addresses for addr in config.SCHOOL_ADDRESSES)


def _headers(message: dict[str, Any]) -> dict[str, str]:
    pairs = message.get("payload", {}).get("headers", [])
    return {h.get("name", "").lower(): h.get("value", "") for h in pairs}


def _sender(raw_from: str) -> str:
    name, addr = parseaddr(raw_from)
    return clean_mail_text(name or addr or "?", SENDER_MAX)


def to_mail_item(message: dict[str, Any], label_names: dict[str, str]) -> MailItem:
    headers = _headers(message)
    received = datetime.fromtimestamp(int(message.get("internalDate", "0")) / 1000, tz=timezone.utc)
    labels = tuple(label_names.get(lid, lid) for lid in message.get("labelIds", []))
    return MailItem(
        message_id=message["id"],
        sender=_sender(headers.get("from", "")),
        subject=clean_mail_text(headers.get("subject", "") or "(без темы)", SUBJECT_MAX),
        snippet=clean_mail_text(message.get("snippet", ""), SNIPPET_MAX),
        received=received,
        labels=labels,
    )


class GmailSource:
    name = "Gmail"

    def __init__(self, client: GoogleClient):
        self._client = client

    def _labels(self) -> dict[str, str]:
        resp = self._client.get(f"{API}/labels") or {}
        return {lab["id"]: lab["name"] for lab in resp.get("labels", [])}

    def _list(self, query: str) -> list[str]:
        resp = self._client.get(f"{API}/messages", {"q": query, "maxResults": LIST_LIMIT}) or {}
        return [m["id"] for m in resp.get("messages", [])]

    def _get(self, message_id: str) -> dict[str, Any]:
        return self._client.get(
            f"{API}/messages/{message_id}",
            {"format": "metadata", "metadataHeaders": list(HEADERS)},
        )

    def fetch(self, now: datetime) -> MailDigest:
        label_names = self._labels()
        skip_ids = {lid for lid, name in label_names.items() if name == config.SKIP_LABEL}
        school_ids = self._list(school_query())
        personal_ids = [mid for mid in self._list(personal_query()) if mid not in set(school_ids)]
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            school_raw = list(pool.map(self._get, school_ids))
            personal_raw = list(pool.map(self._get, personal_ids))
        digest = tag_account(build_digest(school_raw, personal_raw, label_names, skip_ids, now), "personal")
        return replace(digest, counts=self._counts(set(label_names.values())))

    def _counts(self, existing: set[str]) -> tuple[tuple[str, int], ...]:
        """How many letters each counted label got in 24 hours (capped at LIST_LIMIT)."""
        return tuple(
            (name, len(self._list(f"label:{name} newer_than:1d -label:{config.SKIP_LABEL}")))
            for name in config.COUNTED_LABELS
            if name in existing
        )


def build_digest(
    school_raw: list[dict[str, Any]],
    personal_raw: list[dict[str, Any]],
    label_names: dict[str, str],
    skip_ids: set[str],
    now: datetime,
) -> MailDigest:
    cutoff = now - timedelta(hours=config.MAIL_WINDOW_HOURS)

    def keep(message: dict[str, Any]) -> bool:
        return not skip_ids.intersection(message.get("labelIds", []))

    school = [
        to_mail_item(m, label_names)
        for m in school_raw
        if keep(m) and is_school(_headers(m))
    ]
    personal_labels = set(config.PERSONAL_LABELS)
    personal = [
        to_mail_item(m, label_names)
        for m in personal_raw
        if keep(m)
        and personal_labels.intersection(label_names.get(lid, "") for lid in m.get("labelIds", []))
    ]

    def recent_sorted(items: list[MailItem]) -> tuple[MailItem, ...]:
        fresh = [i for i in items if i.received >= cutoff]
        return tuple(sorted(fresh, key=lambda i: i.received, reverse=True))

    return MailDigest(school=recent_sorted(school), personal=recent_sorted(personal))


def school_inbox_query() -> str:
    return "in:inbox newer_than:1d -category:promotions -category:social"


class SchoolInboxSource(GmailSource):
    """The school mailbox itself: everything in its inbox from the last 24 hours is school mail."""

    name = "Gmail (школа)"

    def fetch(self, now: datetime) -> MailDigest:
        label_names = self._labels()
        skip_ids = {lid for lid, name in label_names.items() if name == config.SKIP_LABEL}
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            raw = list(pool.map(self._get, self._list(school_inbox_query())))
        return tag_account(build_inbox_digest(raw, label_names, skip_ids, now), "school")


def tag_account(digest: MailDigest, account: str) -> MailDigest:
    return replace(
        digest,
        school=tuple(replace(m, account=account) for m in digest.school),
        personal=tuple(replace(m, account=account) for m in digest.personal),
    )


def build_inbox_digest(
    raw: list[dict[str, Any]], label_names: dict[str, str], skip_ids: set[str], now: datetime
) -> MailDigest:
    cutoff = now - timedelta(hours=config.MAIL_WINDOW_HOURS)
    items = [
        to_mail_item(m, label_names)
        for m in raw
        if not skip_ids.intersection(m.get("labelIds", []))
    ]
    fresh = sorted((i for i in items if i.received >= cutoff), key=lambda i: i.received, reverse=True)
    return MailDigest(school=tuple(fresh))


def merge_digests(a: MailDigest, b: MailDigest) -> MailDigest:
    """Combine two mailboxes; a forwarded copy of the same letter is shown once."""

    def dedupe(items: tuple[MailItem, ...]) -> tuple[MailItem, ...]:
        seen: set[tuple[str, str]] = set()
        out = []
        for item in sorted(items, key=lambda i: i.received, reverse=True):
            key = (item.sender.casefold(), item.subject.casefold())
            if key not in seen:
                seen.add(key)
                out.append(item)
        return tuple(out)

    totals: dict[str, int] = {}
    for name, n in a.counts + b.counts:
        totals[name] = totals.get(name, 0) + n
    return MailDigest(
        school=dedupe(a.school + b.school),
        personal=dedupe(a.personal + b.personal),
        counts=tuple(totals.items()),
    )
