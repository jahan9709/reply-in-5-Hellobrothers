import pytest

from triage import inbox as module
from triage.inbox import Inbox, Refused
from triage.models import DealTerms, Decision, Email, FileReport
from triage.pipeline import Result
from triage.reply import Reply, draft_reply as real_draft_reply

EMAIL = Email(id="a", from_email="priya@copperpan.example", subject="Video", body="We pay $2,400. Call 555 for help.")


@pytest.fixture
def box(tmp_path, monkeypatch):
    def process(email, with_reply=True):
        return Result(id=email.id, terms=DealTerms(compensation="$2,400"),
                      decision=Decision(label="deal", rule="5", needs_review=True, locked_actions=["pay"]),
                      reply=Reply(kind="verify", subject="Re: Video", body="We'll check first."))

    def redraft(email, decision, terms, verified, answer, request):
        return None if decision.label != "deal" else Reply(
            kind="verify" if decision.locked_actions else "draft", subject="Re: Video", body="Thanks!")

    monkeypatch.setattr(module, "process", process)
    monkeypatch.setattr(module, "draft_reply", redraft)
    made = Inbox(tmp_path / "inbox.json")
    made.add(EMAIL)
    made._pool.shutdown(wait=True)
    return made


def test_contact_from_the_email_does_not_unlock(box):
    with pytest.raises(Refused, match="in the email itself"):
        box.verify("a", "pay", "Priya", "priya@copperpan.example")
    assert box.view()[0]["open_locks"] == ["pay"]


def test_verified_contact_unlocks_and_writes_the_real_reply(box):
    assert box.answer("a", "info")["reply"]["kind"] == "verify"
    item = box.verify("a", "pay", "Dana at reception", "+00 1234 5678")
    assert item["open_locks"] == [] and item["reply"]["kind"] == "draft"


def test_nothing_is_written_until_the_manager_answers(box, monkeypatch):
    assert box.view()[0]["reply"] is None
    with pytest.raises(Refused):
        box.approve("a", "Hello", checked=True)
    monkeypatch.setattr(module, "draft_reply", real_draft_reply)
    no = box.answer("a", "decline")["reply"]
    assert no["kind"] == "fixed" and "pass on this one" in no["body"]
    assert box.answer("a", None)["reply"] is None


def test_scam_gets_no_answer(box):
    box.correct("a", "scam")
    with pytest.raises(Refused):
        box.answer("a", "info")


def test_approval_rechecks_the_managers_edits(box):
    box.answer("a", "info")
    with pytest.raises(Refused, match="Number not in the email: 9000"):
        box.approve("a", "How about $9,000?", checked=False)
    assert box.approve("a", "How about $9,000?", checked=True)["approved_text"] == "How about $9,000?"


def test_scam_cannot_be_approved(box):
    box.correct("a", "scam")
    with pytest.raises(Refused):
        box.approve("a", "Hello", checked=True)


def test_state_survives_a_restart_of_the_app(box):
    box.correct("a", "spam")
    assert Inbox(box._store).view()[0]["label"] == "spam"


def test_restarting_the_demo_clears_decisions(box):
    box.answer("a", "info")
    box.verify("a", "pay", "Dana", "+00 1234 5678")
    item = box.restart()[0]
    assert item["open_locks"] == ["pay"] and item["answer"] is None and item["reply"] is None


def test_checking_a_file_reads_the_email_again_and_restart_undoes_it(box, monkeypatch):
    again = Inbox(box._store)
    monkeypatch.setattr(module, "inspect", lambda name, data: FileReport(name=name, text="Sign in here"))
    again.check_file("a", "brief.pdf", b"x")
    again._pool.shutdown(wait=True)
    item = again.view()[0]
    assert item["email"]["files"][0]["text"] == "Sign in here" and item["result"]

    fresh = Inbox(box._store)
    fresh.restart()
    fresh._pool.shutdown(wait=True)
    assert fresh.view()[0]["email"]["files"] == [] and fresh.view()[0]["result"]


def test_asking_for_more_pay_needs_an_amount_and_allows_that_amount(box):
    with pytest.raises(Refused, match="what you want"):
        box.answer("a", "negotiate", "  ")
    box.answer("a", "negotiate", "$3,000")
    assert box.approve("a", "Could the pay be $3,000?", checked=False)["approved_at"]


def test_the_allowed_amount_is_forgotten_with_the_answer(box):
    box.answer("a", "negotiate", "$3,000")
    box.answer("a", "info")
    with pytest.raises(Refused, match="Number not in the email: 3000"):
        box.approve("a", "Could the pay be $3,000?", checked=False)
