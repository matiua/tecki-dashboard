from datetime import datetime, timezone

from dashboard.classify import ANNOUNCEMENT, ASSIGNMENT, LETTER, SHARED, SYSTEM, classify, group
from dashboard.models import MailItem

WHEN = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)


def mail(sender: str, subject: str, snippet: str = "") -> MailItem:
    return MailItem("x", sender, subject, snippet, WHEN)


def test_classroom_assignment_with_course():
    m = classify(mail(
        "Anna Moss (Classroom)", 'New assignment: "1. Natural selection"',
        "Notification settings 13A Biology HL Mrs Moss Biology New assignment 1. Natural selection See details",
    ))
    assert (m.kind, m.title, m.course, m.who) == (ASSIGNMENT, "1. Natural selection", "13A Biology HL", "Anna Moss")


def test_classroom_announcement_drops_school_year():
    m = classify(mail(
        "Hugo Hale (Classroom)", 'New announcement: "For today\'s notes "',
        "Notification settings Economics 13Z - 2026-27 New announcement For today's notes See details",
    ))
    assert (m.kind, m.title, m.course) == (ANNOUNCEMENT, "For today's notes", "Economics 13Z")


def test_classroom_without_snippet_still_works():
    m = classify(mail("Emma Lowe (Classroom)", 'New announcement: "Hi all, Please register in the study…"'))
    assert m.kind == ANNOUNCEMENT and m.course == "" and m.title.startswith("Hi all")


def test_due_reminder_is_assignment():
    assert classify(mail("Google Classroom (Classroom)", 'Due tomorrow: "Essay plan"')).kind == ASSIGNMENT


def test_bounce_is_system():
    m = classify(mail("Mail Delivery Subsystem", "Delivery Status Notification (Failure)", "Message blocked"))
    assert m.kind == SYSTEM


def test_shared_sheet():
    m = classify(mail("Niamh Thompson (via Google Sheets)", "Spreadsheet shared with you: ‘Untitled spreadsheet’"))
    assert (m.kind, m.title, m.who) == (SHARED, "Untitled spreadsheet", "Niamh Thompson")


def test_person_is_letter():
    assert classify(mail("Vladyslav Sokolov", "(без темы)", "asd")).kind == LETTER


def test_group_keeps_order_and_skips_empty():
    groups = group((
        mail("Vladyslav Sokolov", "Hi"),
        mail("Anna Moss (Classroom)", 'New assignment: "A"'),
    ))
    assert list(groups) == [ASSIGNMENT, LETTER]
