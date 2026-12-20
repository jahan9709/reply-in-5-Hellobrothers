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

    def redraft(email, decision, terms, verified, answer, request, contact):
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


def next_email(box, **change):
    box._pool = module.ThreadPoolExecutor(max_workers=1)
    return box.add(EMAIL.model_copy(update={"id": "b", "body": "Here is the contract.", **change}))["email"]


def test_next_email_after_a_yes_continues_the_deal_with_its_history(box):
    box.answer("a", "info")
    box.approve("a", "What is the timeline?", checked=False)
    email = next_email(box)
    assert email["continues_deal"] and [m["ours"] for m in email["history"]] == [False, True]
    assert "What is the timeline?" in email["earlier"]


@pytest.mark.parametrize("answer, change", [
    (None, {}), ("decline", {}), ("info", {"from_email": "priya@copperpann.example"}), ("info", {"failed_checks": ["DMARC"]})])
def test_no_yes_or_another_or_faked_sender_is_a_new_email(box, answer, change):
    if answer:
        box.answer("a", answer)
        box.approve("a", "Thank you.", checked=False)
    email = next_email(box, **change)
    assert not email["continues_deal"] and not any(m["ours"] for m in email["history"])


def test_meeting_puts_time_and_link_in_the_reply_exactly(box, monkeypatch):
    monkeypatch.setattr(module, "draft_reply", real_draft_reply)
    with pytest.raises(Refused):
        box.answer("a", "meeting")
    box.verify("a", "pay", "Dana", "+00 1234 5678")
    when, link = "Tuesday, December 22 at 3:00 PM GMT+9", "https://meet.example/abc-123"
    item = box.answer("a", "meeting", when, link, 1_800_000_000)
    assert when in item["reply"]["body"] and link in item["reply"]["body"] and item["meeting_at"] == 1_800_000_000
    assert box.approve("a", item["reply"]["body"], checked=False)["approved_at"]


def test_phone_number_is_not_shared_while_something_is_locked(box, monkeypatch):
    monkeypatch.setattr(module, "draft_reply", real_draft_reply)
    reply = box.answer("a", "call", "Tuesday at 3 PM", "+82 10 0000 0000")["reply"]
    assert reply["kind"] == "verify" and "0000" not in reply["body"]


def test_reminder_needs_a_future_time_and_ends_with_the_reply(box):
    with pytest.raises(Refused, match="future"):
        box.remind("a", 1)
    assert box.remind("a", module.time.time() + 3600)["remind_at"]
    assert box.remind("a", None)["remind_at"] is None
    box.remind("a", module.time.time() + 3600)
    box.answer("a", "info")
    assert box.approve("a", "Hello.", checked=False)["remind_at"] is None


def test_two_unanswered_emails_become_one_conversation_without_a_yes(box):
    email = next_email(box)
    assert [m["text"] for m in email["history"]] == [EMAIL.body] and not email["continues_deal"]


def test_a_scam_is_never_pulled_into_a_conversation(box):
    box.correct("a", "scam")
    assert next_email(box)["history"] == []


@pytest.mark.parametrize("answer, continues", [("info", True), ("decline", False)])
def test_answering_the_earlier_email_puts_the_answer_into_the_newer_one(box, answer, continues):
    next_email(box)
    box._pool.shutdown(wait=True)
    box.answer("a", answer)
    box.approve("a", "Our answer.", checked=False)
    newer = box.view()[1]
    assert [(m["ours"], m["text"]) for m in newer["email"]["history"]] == [(False, EMAIL.body), (True, "Our answer.")]
    assert newer["email"]["continues_deal"] is continues and newer["approved_at"] is None
