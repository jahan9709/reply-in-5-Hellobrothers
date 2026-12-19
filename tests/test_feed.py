import time

import pytest

from triage import inbox as module
from triage.feed import Feed, PracticeEmails
from triage.inbox import Inbox
from triage.models import Decision, DealTerms, Email
from triage.pipeline import Result


def wait_for(check):
    end = time.time() + 5
    while not check():
        assert time.time() < end, "took too long"
        time.sleep(0.01)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "process", lambda email: Result(
        id=email.id, terms=DealTerms(), decision=Decision(label="spam", rule="3")))
    file = tmp_path / "practice.jsonl"
    file.write_text("\n".join(
        Email(id=f"p{n}", from_email="a@b.example", body="hi").model_dump_json() for n in range(3)), encoding="utf-8")
    box = Inbox(tmp_path / "inbox.json")
    return box, PracticeEmails(box, [file])


def test_every_email_arrives_once_and_then_it_stops(setup):
    box, practice = setup
    feed = Feed(box, practice, seconds=0)
    feed.start()
    wait_for(lambda: not feed.running)
    assert {i["email"]["id"] for i in box.view()} == practice.ids and len(box.view()) == 3


def test_nothing_arrives_after_stop_and_start_continues(setup):
    box, practice = setup
    feed = Feed(box, practice, seconds=60)
    feed.start()
    feed.start()  # a second click must not double the speed
    wait_for(lambda: len(box.view()) == 1)
    feed.stop()
    assert not feed.running
    time.sleep(0.1)
    assert len(box.view()) == 1
    feed.start()
    wait_for(lambda: len(box.view()) == 2)
    feed.stop()


def test_restart_removes_only_practice_emails(setup):
    box, practice = setup
    box.add(Email(id="mine", from_email="a@b.example", body="hi"))
    box.add(practice())
    assert [i["email"]["id"] for i in box.restart(remove=practice.ids)] == ["mine"]
