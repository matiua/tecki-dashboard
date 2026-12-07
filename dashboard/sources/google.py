"""Read-only Google API client: refresh token -> access token -> GET requests."""
from __future__ import annotations

from typing import Any

from .. import config
from ..http import Fetch, request_json

TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPES = (
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/calendar.readonly",
)
DRIVE_READONLY = "https://www.googleapis.com/auth/drive.readonly"
# Drive is read only in the school account (IA, coursework); the personal Drive is never touched.
ACCOUNT_SCOPES = {"personal": SCOPES, "school": SCOPES + (DRIVE_READONLY,)}


class GoogleClient:
    """Only issues GET requests, so it cannot change mail or calendar data."""

    def __init__(self, client_id: str, client_secret: str, refresh_token: str, fetch: Fetch = request_json):
        self._client_id = client_id
        self._client_secret = client_secret
        self._refresh_token = refresh_token
        self._fetch = fetch
        self._access_token: str | None = None

    def _token(self) -> str:
        if self._access_token is None:
            resp = self._fetch(
                "POST",
                TOKEN_URL,
                form={
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                    "refresh_token": self._refresh_token,
                    "grant_type": "refresh_token",
                },
            )
            self._access_token = resp["access_token"]
        return self._access_token

    def get(self, url: str, params: dict[str, Any] | None = None) -> Any:
        return self._fetch("GET", url, headers={"Authorization": f"Bearer {self._token()}"}, params=params)


def default_client(account: str = "personal") -> GoogleClient:
    token_var, _ = config.GOOGLE_ACCOUNTS[account]
    return GoogleClient(
        config.get_secret("GOOGLE_CLIENT_ID"),  # type: ignore[arg-type]
        config.get_secret("GOOGLE_CLIENT_SECRET"),  # type: ignore[arg-type]
        config.get_secret(token_var),  # type: ignore[arg-type]
    )
