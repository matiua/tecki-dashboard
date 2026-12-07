from dashboard import config
from dashboard.fakes import LABELS, fake_gmail_raw
from dashboard.sources.gmail import GmailSource, build_digest, is_school, personal_query, school_query


def digest(now):
    school, personal = fake_gmail_raw(now)
    return build_digest(school, personal, LABELS, {"L_AUTH"}, now)


def test_queries_exclude_authenticator():
    for q in (school_query(), personal_query()):
        assert "-label:Authenticator" in q and "newer_than:1d" in q
    for addr in config.SCHOOL_ADDRESSES:
        assert f"to:{addr}" in school_query()
    assert "from:school.example.org" in school_query()


def test_school_mail_by_sender_or_recipient(now):
    ids = [m.message_id for m in digest(now).school]
    assert ids == ["s1", "s2"]  # newest first; s3 too old, s4 Authenticator


def test_authenticator_mail_is_skipped_everywhere(now):
    d = digest(now)
    all_ids = {m.message_id for m in d.school + d.personal}
    assert "s4" not in all_ids and "p3" not in all_ids


def test_personal_only_urgent_and_family_and_masked(now):
    d = digest(now)
    assert [m.message_id for m in d.personal] == ["p1", "p2"]
    bank = d.personal[0]
    assert "4111" not in bank.subject
    assert "12345678" not in bank.snippet and "7781" not in bank.snippet
    assert d.personal[1].snippet.startswith("Приезжай к 18:00 & захвати")


def test_is_school_ignores_empty_headers():
    assert is_school({"to": "Student <student@school.example.org>", "cc": ""})
    assert not is_school({"from": "a@evil-school.example.org.example", "to": "me@gmail.com"})


class FakeClient:
    def __init__(self, now):
        self.calls = []
        school, personal = fake_gmail_raw(now)
        self.messages = {m["id"]: m for m in school + personal}
        self.school = [m["id"] for m in school]
        self.personal = [m["id"] for m in personal]

    def get(self, url, params=None):
        self.calls.append((url, params))
        if url.endswith("/labels"):
            return {"labels": [{"id": k, "name": v} for k, v in LABELS.items()]}
        if url.endswith("/messages"):
            ids = self.school if "school.example" in params["q"] else self.personal
            return {"messages": [{"id": i} for i in ids]}
        return self.messages[url.rsplit("/", 1)[1]]


def test_source_reads_metadata_only(now):
    client = FakeClient(now)
    result = GmailSource(client).fetch(now)
    assert [m.message_id for m in result.school] == ["s1", "s2"]
    gets = [p for u, p in client.calls if "/messages/" in u]
    assert gets and all(p["format"] == "metadata" for p in gets)


def test_school_inbox_skips_authenticator_and_old(now):
    from datetime import timedelta
    from dashboard.fakes import _msg
    from dashboard.sources.gmail import build_inbox_digest, school_inbox_query

    h = timedelta(hours=1)
    raw = [
        _msg("a", now - h, "T <t@school.example.org>", "Lesson moved", "Room 12", ["INBOX"]),
        _msg("b", now - h, "IT <it@school.example.org>", "Code", "Your code 123456", ["INBOX", "L_AUTH"]),
        _msg("c", now - 30 * h, "T <t@school.example.org>", "Old", "old", ["INBOX"]),
    ]
    digest = build_inbox_digest(raw, {"L_AUTH": "Authenticator"}, {"L_AUTH"}, now)
    assert [m.message_id for m in digest.school] == ["a"]
    assert "in:inbox" in school_inbox_query() and "newer_than:1d" in school_inbox_query()
