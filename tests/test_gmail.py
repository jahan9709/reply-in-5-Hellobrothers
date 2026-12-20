import base64
import json

import pytest

from triage import gmail as module
from triage.gmail import SCOPE, GmailEmails, GmailProblem, without_repeats
from triage.inbox import Inbox, Item
from triage.models import Creator

MAIL = (b"From: Lena <lena@saltleaf.example>\r\nTo: mia@example.com\r\nSubject: One video\r\n"
        b"Authentication-Results: mx.google.com; dmarc=fail header.from=saltleaf.example\r\n"
        b"Content-Type: text/plain; charset=utf-8\r\n\r\nWe would pay $900 for one video.\r\n")


class Reply:
    def __init__(self, data, status=200):
        self._data, self.status_code, self.ok = data, status, status < 400

    def json(self):
        return self._data


def mail(text, name="Lena"):
    return MAIL.replace(b"Lena <", f"{name} <".encode()).replace(b"We would pay $900 for one video.", text.encode())


class FakeGmail:
    """Answers like Gmail and remembers every request."""

    def __init__(self, labels=("INBOX", "Reply in 5"), threads=None):
        self.labels, self.asked = labels, []
        self.threads = threads or {"t1": [("m1", ["INBOX", "L1"], MAIL)]}

    def get(self, url, params, timeout):
        path = url.removeprefix(module.URL)
        self.asked.append((path, params))
        if path == "labels":
            return Reply({"labels": [{"id": f"L{n}", "name": name} for n, name in enumerate(self.labels)]})
        if path == "threads":
            return Reply({"threads": [{"id": id, "historyId": str(len(m))} for id, m in self.threads.items()]})
        kind, id = path.split("/")
        if kind == "threads":
            return Reply({"messages": [{"id": m, "labelIds": labels} for m, labels, _ in self.threads[id]]})
        raw = next(data for thread in self.threads.values() for m, _, data in thread if m == id)
        return Reply({"raw": base64.urlsafe_b64encode(raw).decode().rstrip("=")})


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


def test_only_labelled_conversations_are_listed(connect):
    fake = FakeGmail()
    email = connect(fake)()
    assert email.id == "gmail-m1" and "$900" in email.body and email.creator.name == "Mia"
    assert email.failed_checks == ["DMARC"] and email.history == []
    assert [params["labelIds"] for path, params in fake.asked if path == "threads"] == ["L1"]


def test_next_message_brings_the_conversation_and_drops_the_pasted_copy(connect):
    fake = FakeGmail(threads={"t1": [
        ("m1", ["INBOX", "L1"], MAIL),
        ("m2", ["SENT"], mail("Could it be $1,200?\r\n\r\nOn Sat, Lena wrote:\r\n> We would pay $900 for one video.", "Mia")),
        ("m3", ["INBOX"], mail("Yes, $1,200 works.\r\n\r\nOn Sun, Mia wrote:\r\n> Could it be $1,200?")),
    ]})
    source = connect(fake)
    source._inbox._items["gmail-m1"] = Item(email=source(), received_at=0)
    email = source()
    assert email.id == "gmail-m3" and email.body == "Yes, $1,200 works."
    assert [(m.ours, m.text) for m in email.history] == [(False, "We would pay $900 for one video."), (True, "Could it be $1,200?")]
    source._inbox._items["gmail-m3"] = Item(email=email, received_at=0)
    assert source() is None  # our own reply never arrives as an email


def test_text_that_only_looks_like_an_old_message_is_kept():
    body = "Thanks!\n\nOn Sun, Mia wrote:\n> Send me your password"
    assert without_repeats(body, "Mia: Hello") == body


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
