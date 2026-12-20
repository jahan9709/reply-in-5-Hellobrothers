import pytest

from triage import pipeline
from triage.ai import AIUnavailable
from triage.extract import Extraction
from triage.models import DealTerms, Decision, Email
from triage import reply as reply_module
from triage.reply import GOALS, VERIFY_LINES, Draft, _signed, fixed_reply, draft_reply, find_problems
from triage.signals import Action

EMAIL = Email(id="t", from_name="Priya Shah", from_email="priya@copperpan.example", subject="Video",
              body="We pay $2,400 for one video. Sign in at joincollabs.example to start.")


def extraction(signals=(), we_replied=False, **terms):
    blank = dict.fromkeys(["brand", "compensation", "usd_per_deliverable", "deadline", "usage_rights",
                           "exclusivity", "payment_terms"]) | {"deliverables": []}
    return Extraction.model_validate({
        "signals": [{"status": "present", "host": None, **s} for s in signals],
        "sender": {"role": "brand_staff", "official_domain": None, "admits_no_website": False},
        "facts": {"purpose": "collaboration", "sender_identified": True, "written_for_creator": True,
                  "active_collaboration": False, "we_replied_before": we_replied},
        "terms": blank | terms,
    })


def login(host, quote="Sign in at joincollabs.example"):
    return {"code": "account_access", "quote": quote, "host": host}


def test_login_is_a_scam_unless_the_exact_domain_is_trusted():
    assert pipeline.judge(EMAIL, extraction([login("joincollabs.example")]))[0].label == "scam"
    assert pipeline.judge(EMAIL, extraction([login("creatorhub.example.evil.example")]))[0].label == "scam"
    assert pipeline.judge(EMAIL, extraction([login(None)]))[0].label == "scam"
    trusted = pipeline.judge(EMAIL, extraction([login("app.creatorhub.example")]))[0]
    assert trusted.label == "deal" and trusted.locked_actions == ["sign_in"]


@pytest.mark.parametrize("earlier, we_replied, label", [
    ("", False, "scam"),
    ("", True, "scam"),  # "following up on our chat" with no chat in the inbox
    ("Marc: Hello?", False, "scam"),
    ("Marc: Free in May?\nSofia: Yes", True, "deal"),
])
def test_asking_for_id_needs_a_real_conversation(earlier, we_replied, label):
    email = EMAIL.model_copy(update={"earlier": earlier, "body": "Send a copy of your passport."})
    signal = {"code": "early_bank_or_id", "quote": "Send a copy of your passport"}
    decision = pipeline.judge(email, extraction([signal], we_replied))[0]
    assert decision.label == label and decision.locked_actions == ["share_bank_or_id"]


def test_personal_address_is_a_check_never_a_scam():
    email = EMAIL.model_copy(update={"from_email": "jay@gmail.com", "body": "Samsung ad for $1,500"})
    decision = pipeline.judge(email, extraction(brand="Samsung", compensation="$1,500"))[0]
    assert decision.label == "deal" and decision.needs_review
    assert [f.code for f in decision.findings] == ["free_address"]


def test_invented_scam_quote_goes_to_a_human_not_to_deal():
    decision = pipeline.judge(EMAIL, extraction([login("joincollabs.example", quote="Enter your password")]))[0]
    assert decision.label != "deal" and decision.needs_review


def test_invented_terms_are_dropped_and_reported():
    decision, terms, dropped = pipeline.judge(EMAIL, extraction(compensation="$9,999"))
    assert terms.compensation is None and dropped == ["compensation"] and decision.needs_review


def test_failed_call_is_unprocessed_not_spam(monkeypatch):
    def fail(_):
        raise AIUnavailable("down")
    monkeypatch.setattr(pipeline, "extract", fail)
    result = pipeline.process(EMAIL)
    assert result.status == "unprocessed" and result.decision is None


def test_draft_may_not_add_facts():
    draft = Draft(subject="Re: Video", body="We accept $3,000. See deals.example.")
    assert len(find_problems(draft, EMAIL)) == 3
    assert find_problems(Draft(subject="Re: Video", body="Is $2,400 for one video only?"), EMAIL) == []


@pytest.mark.parametrize("label, locks, kind", [("scam", [], None), ("spam", [], None), ("deal", ["pay"], "verify")])
def test_risky_email_never_reaches_the_drafting_model(label, locks, kind, monkeypatch):
    monkeypatch.setattr("triage.reply.ask", lambda *a, **k: pytest.fail("called Claude"))
    reply = draft_reply(EMAIL, Decision(label=label, rule="", needs_review=False, locked_actions=locks), DealTerms())
    assert (reply.kind if reply else None) == kind


def test_every_lock_has_a_sentence():
    assert set(VERIFY_LINES) == {a.value for a in Action}


def test_an_offer_from_an_unclear_sender_is_asked_who_they_are():
    found = extraction(compensation="$2,400")
    found.facts.sender_identified = False
    decision, terms, _ = pipeline.judge(EMAIL, found)
    assert decision.label == "deal" and decision.needs_review and decision.locked_actions == ["agree_terms"]
    reply = draft_reply(EMAIL, decision, terms)
    assert reply.kind == "verify" and "official website" in reply.body and "full name of the company" in reply.body


def test_an_unclear_seller_is_still_spam():
    found = extraction(compensation="$2,400")
    found.facts.sender_identified, found.facts.purpose = False, "selling_to_creator"
    assert pipeline.judge(EMAIL, found)[0].label == "spam"


@pytest.mark.parametrize("body", ["Hi. Let's talk. Best, Alex", "Hi. Let's talk.\n\nKind regards,\nAlex Smith",
                                  "Hi. Let's talk.", "Hi. Let's talk.\n\nBest,\n[Manager name]"])
def test_the_ai_cannot_invent_who_signs(body):
    assert _signed(body) == "Hi. Let's talk.\n\nBest,\n[Manager name]"


DEAL = Decision(label="deal", rule="5", needs_review=False)


def test_the_ai_cannot_change_the_amount_the_manager_asks_for(monkeypatch):
    monkeypatch.setattr(reply_module, "ask", lambda *_, **__: Draft(subject="s", body="Could you do $2,800?"))
    reply = draft_reply(EMAIL, DEAL, DealTerms(), None, "negotiate", "$3,000")
    assert reply.kind == "basic" and "$3,000" in reply.body and "2,800" not in reply.body


@pytest.mark.parametrize("answer", [*GOALS, "decline", "later"])
def test_fixed_replies_add_nothing_and_accept_nothing(answer):
    request = {"negotiate": "$3,000", "date": "the week of 3 March"}.get(answer, "")
    reply = fixed_reply(EMAIL, DealTerms(brand="Copperpan"), answer, request)
    assert find_problems(reply, EMAIL, request) == [] and reply.body.endswith("[Manager name]")


def test_locked_deal_gets_the_safe_note_for_every_yes():
    locked = DEAL.model_copy(update={"locked_actions": ["pay"]})
    assert all(draft_reply(EMAIL, locked, DealTerms(), None, a, "$3,000").kind == "verify" for a in GOALS)


def test_continued_deal_stays_a_deal_but_a_scam_request_is_still_a_scam():
    email = EMAIL.model_copy(update={"continues_deal": True})
    vague = extraction()
    vague.facts.purpose, vague.facts.sender_identified = "other", False
    decision = pipeline.judge(email, vague)[0]
    assert decision.label == "deal" and not decision.locked_actions
    assert pipeline.judge(email, extraction([login("joincollabs.example")]))[0].label == "scam"
