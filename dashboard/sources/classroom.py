"""Upcoming published Classroom coursework, fetched with read-only scopes."""
from datetime import date, datetime, timedelta
from urllib.parse import quote, urlsplit

from .. import config
from ..models import Event
from ..sanitize import clean_mail_text

API = "https://classroom.googleapis.com/v1"
TOKEN = "GOOGLE_REFRESH_TOKEN_CLASSROOM"
SCOPES = tuple("https://www.googleapis.com/auth/classroom." + suffix for suffix in (
    "courses.readonly", "coursework.me.readonly",
))


class ClassroomSource:
    def __init__(self, client):
        self.client = client

    def pages(self, endpoint, key, **params):
        seen = set()
        while True:
            page = self.client.get(API + endpoint, params)
            yield from page.get(key, ())
            token = page.get("nextPageToken")
            if not token:
                return
            if token in seen:
                raise ValueError("Repeated Classroom page token")
            seen.add(token)
            params["pageToken"] = token

    def fetch(self, now: datetime) -> tuple[Event, ...]:
        today = now.astimezone(config.TZ).date()
        horizon = today + timedelta(days=config.DEADLINE_WINDOW_DAYS)
        events = []
        for course in self.pages("/courses", "courses", courseStates="ACTIVE", studentId="me"):
            endpoint = "/courses/" + quote(course["id"], safe="") + "/courseWork"
            for work in self.pages(endpoint, "courseWork", courseWorkStates="PUBLISHED"):
                try:
                    due = date(**work.get("dueDate", {}))
                except (TypeError, ValueError):
                    continue
                if not today <= due <= horizon:
                    continue
                title = clean_mail_text(work.get("title") or "Задание", 80)
                url = work.get("alternateLink") or ""
                link = urlsplit(url)
                events.append(Event(title, due, all_day=True, source="classroom",
                                    url=url if link.scheme == "https" and link.netloc == "classroom.google.com" else ""))
        return tuple(events)
