from datetime import datetime

from dashboard import config
from dashboard.rank import deadlines
from dashboard.sources.classroom import ClassroomSource


def test_published_classroom_deadline_keeps_source_link_across_pages():
    class Client:
        def get(self, url, params):
            if url.endswith("/courses"):
                assert params["studentId"] == "me"
                return {"courses": [{"id": "biology"}]}
            assert params["courseWorkStates"] == "PUBLISHED"
            if not params.get("pageToken"):
                return {"courseWork": [{"title": "No due date"}], "nextPageToken": "next"}
            return {"courseWork": [{
                "title": "Cell worksheet",
                "dueDate": {"year": 2026, "month": 12, "day": 5},
                "alternateLink": "https://classroom.google.com/c/example/a/example/details",
            }]}

    now = datetime(2026, 12, 4, tzinfo=config.TZ)
    items = deadlines(ClassroomSource(Client()).fetch(now), now.date())
    assert len(items) == 1
    assert items[0].title == "Cell worksheet"
    assert items[0].url.startswith("https://classroom.google.com/")
