import base64
import json

import pytest

from triage import gmail as module
from triage.gmail import SCOPE, GmailEmails, GmailProblem
from triage.inbox import Inbox
from triage.models import Creator

MAIL = (b"From: Lena <lena@saltleaf.example>\r\nTo: mia@example.com\r\nSubject: One video\r\n"
        b"Authentication-Results: mx.google.com; dmarc=fail header.from=saltleaf.example\r\n"
        b"Content-Type: text/plain; charset=utf-8\r\n\r\nWe would pay $900 for one video.\r\n")


class Reply:
    def __init__(self, data, status=200):
        self._data, self.status_code, self.ok = data, status, status < 400

    def json(self):
        return self._data


class FakeGmail:
    """Answers like Gmail and remembers every request."""

    def __init__(self, labels=("INBOX", "Reply in 5"), messages=("m2", "m1")):
        self.labels, self.messages, self.asked = labels, messages, []

    def get(self, url, params, timeout):
        path = url.removeprefix(module.URL)
        self.asked.append((path, params))
        if path == "labels":
            return Reply({"labels": [{"id": f"L{n}", "name": name} for n, name in enumerate(self.labels)]})
        if path == "messages":
            return Reply({"messages": [{"id": id} for id in self.messages]})
        return Reply({"raw": base64.urlsafe_b64encode(MAIL).decode().rstrip("=")})


@pytest.fixture
def connect(tmp_path, monkeypatch):
    (tmp_path / "gmail_client.json").write_text("{}")
    (tmp_path / "gmail_token.json").write_text(json.dumps(
        {"token": "t", "refresh_token": "r", "client_id": "c", "client_secret": "s"}))

    def made(fake):
        monkeypatch.setattr(module, "AuthorizedSession", lambda credentials: fake)
        source = GmailEmails(Inbox(tmp_path / "inbox.json"), tmp_path, Creator(name="Mia"))
        source.connect()
        return source
    return made


def test_only_labelled_emails_are_listed_oldest_first(connect):
    fake = FakeGmail()
    email = connect(fake)()
    assert email.id == "gmail-m1" and "$900" in email.body and email.creator.name == "Mia"
    assert email.failed_checks == ["DMARC"]
    assert [params["labelIds"] for path, params in fake.asked if path == "messages"] == ["L1"]


def test_no_label_means_nothing_is_read(connect):
    fake = FakeGmail(labels=("INBOX",))
    with pytest.raises(GmailProblem, match="Make a label"):
        connect(fake)
    assert [path for path, _ in fake.asked] == ["labels"]


def test_permission_is_read_only():
    assert SCOPE.endswith("gmail.readonly")


def test_not_offered_without_a_client_file(tmp_path):
    source = GmailEmails(Inbox(tmp_path / "inbox.json"), tmp_path, Creator())
    assert not source.available
    (tmp_path / "gmail_client.json").write_text("")  # an empty download is not a client file
    assert not source.available
