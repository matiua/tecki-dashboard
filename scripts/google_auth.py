"""One-time Google sign-in on your Mac -> refresh token saved to the Keychain.
Run once per account:

    python scripts/google_auth.py                    # personal Gmail
    python scripts/google_auth.py --account school   # school mailbox

Uses the loopback redirect (http://127.0.0.1:<port>) with PKCE.
Scopes: gmail.readonly + calendar.readonly. The token is never printed.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import http.server
import secrets
import socket
import urllib.parse
import webbrowser

from _secrets import get_secret, save_to_keychain

from dashboard.sources.classroom import SCOPES as CLASSROOM_SCOPES, TOKEN as CLASSROOM_TOKEN
from dashboard.config import GOOGLE_ACCOUNTS, SCHOOL_DOMAIN
from dashboard.http import request_json
from dashboard.sources.google import ACCOUNT_SCOPES, TOKEN_URL

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--account", choices=sorted(GOOGLE_ACCOUNTS), default="personal")
    parser.add_argument("--classroom", action="store_true", help="Authorize Classroom separately, read-only")
    args = parser.parse_args()
    account = "school" if args.classroom else args.account
    token_var, login_hint = GOOGLE_ACCOUNTS[account]
    scopes = ACCOUNT_SCOPES[account]
    if args.classroom:
        token_var = CLASSROOM_TOKEN
        scopes = CLASSROOM_SCOPES + ("https://www.googleapis.com/auth/userinfo.email",)
    client_id = get_secret("GOOGLE_CLIENT_ID")
    client_secret = get_secret("GOOGLE_CLIENT_SECRET")
    port = _free_port()
    redirect = f"http://127.0.0.1:{port}"
    state = secrets.token_urlsafe(16)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    params = {
        "client_id": client_id,
        "redirect_uri": redirect,
        "response_type": "code",
        "scope": " ".join(scopes),
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    if login_hint:
        params["login_hint"] = login_hint
    url = AUTH_URL + "?" + urllib.parse.urlencode(params)
    result: dict[str, str] = {}

    class Callback(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            query = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            result.update(query)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("Готово, окно можно закрыть.".encode())

        def log_message(self, *args) -> None:
            return

    print("Открываю браузер для входа в Google...")
    webbrowser.open(url)
    with http.server.HTTPServer(("127.0.0.1", port), Callback) as server:
        server.timeout = 300
        server.handle_request()

    if result.get("state") != state or "code" not in result:
        print("Вход не завершён:", result.get("error", "нет кода"))
        return 1
    tokens = request_json("POST", TOKEN_URL, form={
        "client_id": client_id,
        "client_secret": client_secret,
        "code": result["code"],
        "code_verifier": verifier,
        "grant_type": "authorization_code",
        "redirect_uri": redirect,
    })
    refresh = tokens.get("refresh_token") if isinstance(tokens, dict) else None
    if not refresh:
        print("Google не вернул refresh token. Удалите доступ приложения в myaccount.google.com/permissions и повторите.")
        return 1
    granted = set((tokens.get("scope") or "").split())
    if "email" in granted:
        granted.add("https://www.googleapis.com/auth/userinfo.email")
    missing = set(scopes) - granted
    if missing:
        need = "Gmail, Календарь и Drive (только чтение)" if account == "school" else "Gmail и Календарь (только чтение)"
        if args.classroom:
            need = "Google Classroom (только чтение) и адрес аккаунта"
        print(f"Не все разрешения выданы. Отметьте все галочки: {need}.")
        print("Не хватает:", ", ".join(sorted(scope.rsplit("/", 1)[-1] for scope in missing)))
        return 1
    profile = request_json(
        "GET",
        ("https://www.googleapis.com/oauth2/v2/userinfo" if args.classroom
         else "https://gmail.googleapis.com/gmail/v1/users/me/profile"),
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    email = profile.get("email" if args.classroom else "emailAddress", "") if isinstance(profile, dict) else ""
    is_school_mail = email.lower().endswith("@" + SCHOOL_DOMAIN)
    if (account == "school") != is_school_mail:
        print(f"Вы вошли как {email}, а это не тот аккаунт для «{account}». Ничего не сохранено, повторите вход.")
        return 1
    save_to_keychain(token_var, refresh)
    print(f"{token_var} сохранён в Связке ключей ({email}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
