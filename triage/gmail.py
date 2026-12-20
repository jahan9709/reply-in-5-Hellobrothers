"""New emails from a Gmail inbox, read only.

Two limits are built in. The permission asked for is `gmail.readonly`, so the app cannot send, change or
delete anything. And only conversations that carry one label are ever read, so the rest of the inbox stays private.
"""
import base64
import re
from pathlib import Path

from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import AuthorizedSession
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from oauthlib.oauth2 import OAuth2Error
from requests import RequestException

from .eml import read_eml
from .evidence import normalize
from .inbox import Inbox
from .models import Creator, Email, Message

SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
URL = "https://gmail.googleapis.com/gmail/v1/users/me/"
LABEL = "Reply in 5"
PREFIX = "gmail-"
SIGN_IN_SECONDS = 180
MAX_HISTORY = 8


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
        self._seen: dict[str, str | None] = {}  # conversation -> its state when nothing new was left in it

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
        self._seen.clear()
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
        """The oldest unread-by-us email in a labelled conversation, together with what was said before it."""
        try:
            present = {item["email"]["id"] for item in self._inbox.view()} | self._unreadable
            for thread in reversed(self._get("threads", labelIds=self._label_id, maxResults=50).get("threads", [])):
                if self._seen.get(thread["id"]) == thread.get("historyId"):
                    continue  # nothing new in it since the last look
                messages = self._get(f"threads/{thread['id']}", format="minimal").get("messages", [])
                first = next((n for n, m in enumerate(messages) if self._label_id in m.get("labelIds", [])), len(messages))
                for at in range(first, len(messages)):
                    id = PREFIX + messages[at]["id"]
                    if _ours(messages[at]) or id in present:
                        continue
                    try:
                        email = self._read(messages[at])
                    except (ValueError, LookupError):
                        self._unreadable.add(id)  # do not try it again every few seconds
                        continue
                    email = email.with_history(self._history(messages[:at])) if at else email
                    return email.model_copy(update={"body": without_repeats(email.body, email.earlier)})
                self._seen[thread["id"]] = thread.get("historyId")
        except GoogleAuthError as error:
            raise GmailProblem("Google needs you to sign in again") from error
        return None

    def _read(self, message: dict) -> Email:
        raw = self._get(f"messages/{message['id']}", format="raw")["raw"]
        return read_eml(PREFIX + message["id"], base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)), self._creator)

    def _history(self, messages: list[dict]) -> list[Message]:
        history: list[Message] = []
        for message in messages[-MAX_HISTORY:]:
            try:
                email = self._read(message)
            except (ValueError, LookupError):
                continue
            text = without_repeats(email.body, "\n".join(m.text for m in history))
            history.append(Message(ours=_ours(message), name=email.from_name, text=text))
        return history


def _ours(message: dict) -> bool:
    labels = message.get("labelIds", [])
    return "SENT" in labels and "INBOX" not in labels  # an email to yourself has both


QUOTE_STARTS = re.compile(r"^[ >]*(?:On\b[^\n]*(?:\n[^\n]*)?\bwrote:|[^\n]*(?:\n[^\n]*)?님이 작성:)[ ]*$", re.M)


def without_repeats(body: str, earlier: str) -> str:
    """Mail programs paste the old messages under a reply. Cut them only if we really have them already,
    so nothing can be hidden from the checks by writing it like an old message."""
    body = body.replace("\r\n", "\n")
    start = QUOTE_STARTS.search(body)
    if not start or not earlier:
        return body
    known = normalize(earlier)
    for line in body[start.end():].splitlines():
        line = normalize(line.lstrip("> "))
        if line and line not in known and not QUOTE_STARTS.match(line):
            return body
    return body[:start.start()].strip() or body
