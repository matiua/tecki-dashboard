"""Tiny JSON-over-HTTP helper on the standard library.

Errors never include the request URL, because Telegram puts the bot token
in the URL path.
"""
from __future__ import annotations

import json
import os
import ssl
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

TIMEOUT_SECONDS = 20
# python.org builds on macOS ship without CA certificates; fall back to the system bundle.
_MACOS_CA = "/etc/ssl/cert.pem"


def _ssl_context() -> ssl.SSLContext:
    paths = ssl.get_default_verify_paths()
    if not paths.cafile and not os.environ.get("SSL_CERT_FILE") and os.path.isfile(_MACOS_CA):
        return ssl.create_default_context(cafile=_MACOS_CA)
    return ssl.create_default_context()


_SSL = _ssl_context()

Fetch = Callable[..., Any]


class HttpError(RuntimeError):
    def __init__(self, status: int, detail: str = ""):
        super().__init__(f"HTTP {status} {detail}".strip())
        self.status = status


def request_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
    json_body: Any = None,
    form: dict[str, str] | None = None,
    raw_body: bytes | None = None,
) -> Any:
    if params:
        url = f"{url}?{urllib.parse.urlencode(params, doseq=True)}"
    hdrs = dict(headers or {})
    data: bytes | None = raw_body
    if json_body is not None:
        data = json.dumps(json_body).encode()
        hdrs["Content-Type"] = "application/json"
    elif form is not None:
        data = urllib.parse.urlencode(form).encode()
        hdrs["Content-Type"] = "application/x-www-form-urlencoded"
    body = request_bytes(method, url, headers=hdrs, data=data)
    if not body:
        return None
    try:
        return json.loads(body)
    except ValueError:
        return body


def request_bytes(
    method: str, url: str, *, headers: dict[str, str] | None = None, data: bytes | None = None
) -> bytes:
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS, context=_SSL) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        raise HttpError(exc.code, _safe_detail(exc.read())) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise HttpError(0, f"network: {type(reason).__name__}") from None


def _safe_detail(body: bytes) -> str:
    """Keep only the short error description returned by the API."""
    try:
        parsed = json.loads(body)
    except ValueError:
        return ""
    if isinstance(parsed, dict):
        desc = parsed.get("description") or parsed.get("error_description")
        err = parsed.get("error")
        if isinstance(err, dict):
            desc = desc or err.get("message")
        elif isinstance(err, str):
            desc = desc or err
        return str(desc)[:200] if desc else ""
    return ""
