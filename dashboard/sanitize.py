"""Masking and escaping for e-mail text.

E-mail content is data only: it is unescaped, masked, shortened and
HTML-escaped for Telegram, never interpreted.
"""
from __future__ import annotations

import html
import re

SNIPPET_MAX = 120
SUBJECT_MAX = 90
MASK = "•••"

_CODE_WORDS = (
    r"code|codes|otp|pin|passcode|password|verification|verify|token|"
    r"код|кода|пароль|пин|подтверждени\w*"
)

# Card numbers: 13-19 digits, optionally grouped with spaces or dashes.
_CARD = re.compile(r"(?<![\w])(?:\d[ \-]?){12,18}\d(?![\w])")
# IBAN: country code, check digits, 11-30 alphanumerics (grouping allowed).
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]){11,30}\b")
# UK sort code.
_SORT_CODE = re.compile(r"\b\d{2}-\d{2}-\d{2}\b")
# Code-like token next to a code word: "code: 4821", "код 12-34-56", "PIN 0000".
_NEAR_CODE = re.compile(
    rf"(?i)\b({_CODE_WORDS})\b([^\w\n]{{0,12}}(?:\w+[^\w\n]{{1,3}}){{0,3}}?)((?:[A-Z]{{1,3}}-)?\d[\d\- ]{{1,10}}\d)(?!\w)"
)
# Any standalone run of 5-12 digits (OTPs, account and reference numbers).
_LONG_DIGITS = re.compile(r"(?<!\w)(?<!\d[.,])\d{5,12}(?!\w|[.,]\d)")
# Split 6-digit codes such as "123 456" or "123-456".
_SPLIT_CODE = re.compile(r"(?<![\w])\d{3}[ \-]\d{3}(?![\w])")


def _mask_card(match: re.Match[str]) -> str:
    digits = re.sub(r"\D", "", match.group(0))
    return f"{MASK}{digits[-4:]}" if len(digits) >= 13 else match.group(0)


def _mask_near_code(match: re.Match[str]) -> str:
    return f"{match.group(1)}{match.group(2)}{MASK}"


def mask_sensitive(text: str) -> str:
    text = _CARD.sub(_mask_card, text)
    text = _IBAN.sub(MASK, text)
    text = _SORT_CODE.sub("••-••-••", text)
    text = _NEAR_CODE.sub(_mask_near_code, text)
    text = _SPLIT_CODE.sub(MASK, text)
    text = _LONG_DIGITS.sub(MASK, text)
    return text


def shorten(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def clean_mail_text(text: str, limit: int) -> str:
    """Raw Gmail text -> masked, shortened plain text (not yet HTML-escaped)."""
    return shorten(mask_sensitive(html.unescape(text or "")), limit)


def esc(text: str) -> str:
    """Escape for Telegram HTML parse mode."""
    return html.escape(text, quote=False)
