import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dashboard import config  # noqa: E402


@pytest.fixture
def now() -> datetime:
    """Friday 4 Dec 2026, 07:00 in London."""
    return datetime(2026, 12, 4, 7, 0, tzinfo=config.TZ)
