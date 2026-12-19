"""New emails from a Gmail inbox, read only.

Two limits are built in. The permission asked for is `gmail.readonly`, so the app cannot send, change or
delete anything. And only emails that carry one label are ever listed, so the rest of the inbox stays private.
"""
import base64
from pathlib import Path

from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import AuthorizedSession
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from oauthlib.oauth2 import OAuth2Error
from requests import RequestException

from .eml import read_eml
from .inbox import Inbox
from .models import Creator, Email

SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
URL = "https://gmail.googleapis.com/gmail/v1/users/me/"
LABEL = "Reply in 5"
PREFIX = "gmail-"
SIGN_IN_SECONDS = 180


class GmailProblem(RuntimeError):
    """Shown to the manager in plain words."""


class GmailEmails:
    """Returns the next labelled email that is not in the inbox yet."""

    def __init__(self, inbox: Inbox, folder: Path, creator: Creator):
        self._inbox, self._creator = inbox, creator
        self._client, self._token = folder / "gmail_client.json", folder / "gmail_token.json"
        self._session: AuthorizedSession | None = None
        self._label_id: str | None = None
        self._unreadable: set[str] = set()

    @property
    def available(self) -> bool:
        return self._client.exists() and self._client.stat().st_size > 0

    def connect(self) -> None:
        """Use the saved permission, or open Google's own sign-in page in the browser."""
        credentials = None
        if self._token.exists():
            try:
                credentials = Credentials.from_authorized_user_file(str(self._token), [SCOPE])
            except ValueError:
                pass  # unreadable: ask again
        if not credentials or not (credentials.valid or credentials.refresh_token):
            credentials = self._sign_in()
        self._session = AuthorizedSession(credentials)
        try:
            self._label_id = self._find_label()
        except GoogleAuthError:  # the permission was withdrawn or has expired
            self._session = AuthorizedSession(self._sign_in())
            self._label_id = self._find_label()

    def _sign_in(self) -> Credentials:
        try:
            flow = InstalledAppFlow.from_client_secrets_file(str(self._client), [SCOPE])
            credentials = flow.run_local_server(port=0, timeout_seconds=SIGN_IN_SECONDS, authorization_prompt_message="",
                                                success_message="Gmail is connected. You can close this tab.")
        except (OAuth2Error, GoogleAuthError, RequestException, ValueError, Warning, AttributeError, OSError) as error:
            raise GmailProblem(f"Google sign-in was not finished ({type(error).__name__})") from None
        self._token.write_text(credentials.to_json(), encoding="utf-8")
        return credentials

    def _get(self, path: str, **params) -> dict:
        try:
            response = self._session.get(URL + path, params=params, timeout=20)
        except RequestException as error:
            raise GmailProblem(f"Gmail could not be reached ({type(error).__name__})") from None
        if not response.ok:
            raise GmailProblem(f"Gmail answered {response.status_code}. Is the Gmail API switched on for this project?")
        return response.json()

    def _find_label(self) -> str:
        for label in self._get("labels").get("labels", []):
            if label["name"].lower() == LABEL.lower():
                return label["id"]
        raise GmailProblem(f'Make a label called "{LABEL}" in Gmail first')

    def __call__(self) -> Email | None:
        try:
            listed = self._get("messages", labelIds=self._label_id, maxResults=50).get("messages", [])
            present = {item["email"]["id"] for item in self._inbox.view()} | self._unreadable
            for message in reversed(listed):  # oldest first
                id = PREFIX + message["id"]
                if id in present:
                    continue
                raw = self._get(f"messages/{message['id']}", format="raw")["raw"]
                try:
                    return read_eml(id, base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)), self._creator)
                except (ValueError, LookupError):
                    self._unreadable.add(id)  # do not try it again every few seconds
        except GoogleAuthError as error:
            raise GmailProblem("Google needs you to sign in again") from error
        return None
