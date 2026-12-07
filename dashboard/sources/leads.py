"""MapLift leads. Not connected yet: plug a real source in behind LeadSource."""
from __future__ import annotations

from datetime import datetime
from typing import Protocol

from ..models import LeadsResult


class LeadSource(Protocol):
    name: str

    def fetch(self, now: datetime) -> LeadsResult: ...


class NotConnectedLeadSource:
    """Placeholder until a MapLift data source is provided."""

    name = "MapLift"

    def fetch(self, now: datetime) -> LeadsResult:
        return LeadsResult(connected=False)
