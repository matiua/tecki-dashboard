"""Rule-based sorting of school mail into kinds. No AI, no message bodies: only
sender name, subject and Gmail's snippet, which are treated as plain data."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .models import MailItem

ASSIGNMENT = "assignment"
ANNOUNCEMENT = "announcement"
LETTER = "letter"
SHARED = "shared"
SYSTEM = "system"

KIND_ORDER = (ASSIGNMENT, ANNOUNCEMENT, LETTER, SHARED, SYSTEM)
KIND_TITLES = {
    ASSIGNMENT: ("📝", "Задания"),
    ANNOUNCEMENT: ("📣", "Объявления"),
    LETTER: ("✉️", "Письма"),
    SHARED: ("📄", "Доступы к файлам"),
    SYSTEM: ("⚙️", "Служебное"),
}

_CLASSROOM_SENDER = re.compile(r"\s*\(Classroom\)\s*$", re.I)
_CLASSROOM_SUBJECT = re.compile(
    r'^(?P<what>New assignment|New announcement|New material|New question|Due tomorrow|Due today|Missing)'
    r'[^:"]*:\s*"?(?P<title>.*?)"?\s*$',
    re.I,
)
_COURSE = re.compile(r"Notification settings\s+(?P<course>.+?)\s+New\s+(?:assignment|announcement|material|question)\b", re.I)
_TEACHER = re.compile(r"\s+(?:Mr|Mrs|Ms|Miss|Mx|Dr)\.?\s.*$")
_YEAR = re.compile(r"\s*-?\s*20\d\d\s*[-–/]\s*\d{2,4}\s*$")
_VIA = re.compile(r"\s*\(via Google [A-Za-z ]+\)\s*$", re.I)
_SHARED_SUBJECT = re.compile(r"shared with you|invited you|открыл[аи]? доступ", re.I)
_SYSTEM_SENDER = re.compile(r"mail delivery|mailer-daemon|postmaster|microsoft outlook", re.I)
_SYSTEM_SUBJECT = re.compile(r"delivery status notification|undeliver|не доставлено|message blocked", re.I)


@dataclass(frozen=True)
class SortedMail:
    item: MailItem
    kind: str
    title: str  # what to show as the headline
    course: str = ""  # Classroom course, when known
    who: str = ""  # person or service behind it


def _course(snippet: str) -> str:
    match = _COURSE.search(snippet)
    if not match:
        return ""
    course = _TEACHER.sub("", match.group("course"))
    return _YEAR.sub("", course).strip(" -–")


def classify(item: MailItem) -> SortedMail:
    sender = item.sender
    if _CLASSROOM_SENDER.search(sender):
        who = _CLASSROOM_SENDER.sub("", sender)
        match = _CLASSROOM_SUBJECT.match(item.subject)
        what = (match.group("what").lower() if match else "")
        title = (match.group("title").strip() if match else item.subject) or item.subject
        kind = ASSIGNMENT if what and ("assignment" in what or "due" in what or "missing" in what) else ANNOUNCEMENT
        return SortedMail(item, kind, title, _course(item.snippet), who)
    if _SYSTEM_SENDER.search(sender) or _SYSTEM_SUBJECT.search(item.subject):
        return SortedMail(item, SYSTEM, item.subject, who=sender)
    if _VIA.search(sender) or _SHARED_SUBJECT.search(item.subject):
        who = _VIA.sub("", sender)
        title = re.sub(r"^.*?shared with you:\s*", "", item.subject, flags=re.I).strip("‘’'\" ")
        return SortedMail(item, SHARED, title or item.subject, who=who)
    return SortedMail(item, LETTER, item.subject, who=sender)


def group(items: tuple[MailItem, ...]) -> dict[str, list[SortedMail]]:
    """Kinds in display order; empty kinds are left out. Newest first inside each kind."""
    groups: dict[str, list[SortedMail]] = {kind: [] for kind in KIND_ORDER}
    for item in items:
        sorted_mail = classify(item)
        groups[sorted_mail.kind].append(sorted_mail)
    return {kind: mails for kind, mails in groups.items() if mails}
