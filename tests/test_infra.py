import pytest

from dashboard import config, store as store_mod
from dashboard.sources.google import GoogleClient
from dashboard.store import FileStore, RedisStore


def test_env_file_parsing(tmp_path):
    env = tmp_path / ".env"
    env.write_text("# c\nA=1\nB = 'two'\n\nbad line\n")
    assert config._read_env_file(env) == {"A": "1", "B": "two"}


def test_missing_secret_names_only(monkeypatch):
    monkeypatch.delenv("NOPE_SECRET", raising=False)
    monkeypatch.setattr(config, "_read_env_file", lambda: {})
    monkeypatch.setattr(config, "_read_keychain", lambda name: None)
    assert config.get_secret("NOPE_SECRET", required=False) is None
    with pytest.raises(config.MissingSecret, match="NOPE_SECRET"):
        config.get_secret("NOPE_SECRET")


def test_env_wins(monkeypatch):
    monkeypatch.setenv("X_TEST", "from-env")
    assert config.get_secret("X_TEST") == "from-env"


def test_file_store(tmp_path):
    s = FileStore(tmp_path)
    assert s.get("a:b") is None
    s.set("a:b", "v")
    assert s.get("a:b") == "v"
    assert s.set_nx("k", "1", 60) and not s.set_nx("k", "2", 60)
    s.delete("k")
    assert s.get("k") is None
    assert s.set_nx("old", "1", -1) and s.get("old") is None  # expired


def test_redis_store_commands(monkeypatch):
    sent = []

    def fake(method, url, headers=None, json_body=None, **kw):
        sent.append((url, headers["Authorization"], json_body))
        return {"result": "OK" if json_body[0] == "SET" else "val"}

    monkeypatch.setattr(store_mod, "request_json", fake)
    r = RedisStore("https://redis.example/", "tok")
    assert r.set_nx("k", "v", 10)
    assert r.get("k") == "val"
    assert sent[0] == ("https://redis.example", "Bearer tok", ["SET", "pd:k", "v", "NX", "EX", "10"])


def test_google_client_refreshes_once_and_only_gets():
    calls = []

    def fetch(method, url, **kw):
        calls.append(method)
        return {"access_token": "at"} if method == "POST" else {"ok": 1}

    c = GoogleClient("id", "secret", "refresh", fetch=fetch)
    c.get("https://x"), c.get("https://y")
    assert calls == ["POST", "GET", "GET"]
