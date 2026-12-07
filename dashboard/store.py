"""Key-value storage: Upstash Redis REST on Vercel, a local folder otherwise."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

from . import config
from .http import request_json

KEY_PREFIX = "pd:"


class Store(Protocol):
    def get(self, key: str) -> str | None: ...
    def set(self, key: str, value: str) -> None: ...
    def set_nx(self, key: str, value: str, ttl_seconds: int) -> bool: ...
    def set_ex(self, key: str, value: str, ttl_seconds: int) -> None: ...
    def delete(self, key: str) -> None: ...


class RedisStore:
    """Upstash Redis via its REST API (no client library needed)."""

    def __init__(self, url: str, token: str, prefix: str = KEY_PREFIX):
        self._url = url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {token}"}
        self._prefix = prefix  # the database may be shared with other projects

    def _cmd(self, *parts: str) -> object:
        resp = request_json("POST", self._url, headers=self._headers, json_body=list(parts))
        return resp.get("result") if isinstance(resp, dict) else None

    def get(self, key: str) -> str | None:
        result = self._cmd("GET", self._prefix + key)
        return result if isinstance(result, str) else None

    def set(self, key: str, value: str) -> None:
        self._cmd("SET", self._prefix + key, value)

    def set_nx(self, key: str, value: str, ttl_seconds: int) -> bool:
        return self._cmd("SET", self._prefix + key, value, "NX", "EX", str(ttl_seconds)) == "OK"

    def set_ex(self, key: str, value: str, ttl_seconds: int) -> None:
        self._cmd("SET", self._prefix + key, value, "EX", str(ttl_seconds))

    def delete(self, key: str) -> None:
        self._cmd("DEL", self._prefix + key)


class FileStore:
    """Local fallback for --dry-run and development."""

    def __init__(self, folder: Path):
        self._folder = folder
        folder.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        return self._folder / quote(key, safe="")

    def _read(self, key: str) -> dict | None:
        path = self._path(key)
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("expires") and data["expires"] < time.time():
            path.unlink(missing_ok=True)
            return None
        return data

    def _write(self, key: str, value: str, expires: float | None) -> None:
        path = self._path(key)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"value": value, "expires": expires}), encoding="utf-8")
        os.replace(tmp, path)

    def get(self, key: str) -> str | None:
        data = self._read(key)
        return data["value"] if data else None

    def set(self, key: str, value: str) -> None:
        self._write(key, value, None)

    def set_nx(self, key: str, value: str, ttl_seconds: int) -> bool:
        if self._read(key) is not None:
            return False
        self._write(key, value, time.time() + ttl_seconds)
        return True

    def set_ex(self, key: str, value: str, ttl_seconds: int) -> None:
        self._write(key, value, time.time() + ttl_seconds)

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


class MemoryStore:
    """In-memory store for tests."""

    def __init__(self, initial: dict[str, str] | None = None):
        self.data: dict[str, str] = dict(initial or {})

    def get(self, key: str) -> str | None:
        return self.data.get(key)

    def set(self, key: str, value: str) -> None:
        self.data = {**self.data, key: value}

    def set_nx(self, key: str, value: str, ttl_seconds: int) -> bool:
        if key in self.data:
            return False
        self.set(key, value)
        return True

    def set_ex(self, key: str, value: str, ttl_seconds: int) -> None:
        self.set(key, value)

    def delete(self, key: str) -> None:
        self.data = {k: v for k, v in self.data.items() if k != key}


def default_store() -> Store:
    url = config.get_secret("UPSTASH_REDIS_REST_URL", required=False) or config.get_secret(
        "KV_REST_API_URL", required=False
    )
    token = config.get_secret("UPSTASH_REDIS_REST_TOKEN", required=False) or config.get_secret(
        "KV_REST_API_TOKEN", required=False
    )
    if url and token:
        return RedisStore(url, token)
    return FileStore(config.PROJECT_ROOT / ".state")
