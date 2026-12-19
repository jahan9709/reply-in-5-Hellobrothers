import pytest

from triage.models import DealTerms, Facts, Finding
from triage.rules import decide

COLLAB = Facts(purpose="collaboration", sender_identified=True, written_for_creator=True, active_collaboration=False,
               we_replied_before=False)
TERMS = DealTerms(brand="Glow", compensation="$500", deliverables=["1 reel"])


def found(*codes, status="present"):
    return [Finding(code=c, quote="q", status=status) for c in codes]


@pytest.mark.parametrize("codes, label, review", [
    ([], "deal", False),
    (["suspicious_login"], "scam", False),
    (["install_to_continue"], "scam", False),
    (["software_download"], "deal", True),  # trying the app being promoted is normal work
    (["unclear_sender"], "deal", True),
    (["sender_mismatch"], "deal", True),
    (["sender_mismatch", "software_download"], "scam", False),
    (["crypto_pay", "chat_only"], "deal", True),
    (["crypto_pay", "chat_only", "pressure"], "scam", False),
    (["unknown_platform", "software_download", "chat_only"], "deal", True),  # two groups, not three
    (["account_connect"], "deal", True),
    (["typo_domain"], "deal", True),  # real companies can own similar domains
    (["typo_domain", "address_change"], "scam", False),
    (["payment_change"], "deal", True),
    (["reply_to_mismatch", "link_mismatch"], "deal", True),  # normal for a company using a mailing service
    (["failed_authentication", "link_mismatch"], "scam", False),
])
def test_signals_decide_the_label(codes, label, review):
    result = decide(found(*codes), [], COLLAB, TERMS)
    assert (result.label, result.needs_review) == (label, review)


def test_thin_offer_is_shown_to_a_person_instead_of_vanishing():
    result = decide([], [], COLLAB.model_copy(update={"written_for_creator": False}), DealTerms())
    assert result.label == "spam" and result.needs_review


def test_unproven_scam_signal_never_becomes_a_deal():
    result = decide([], found("credential_request"), COLLAB, TERMS)
    assert result.label != "deal" and result.needs_review


def test_unclear_signal_asks_a_human():
    result = decide(found("suspicious_login", status="unclear"), [], COLLAB, TERMS)
    assert result.label == "deal" and result.needs_review and "sign_in" in result.locked_actions


@pytest.mark.parametrize("change, terms, label, rule", [
    ({"purpose": "selling_to_creator"}, DealTerms(), "spam", "3"),
    ({"written_for_creator": False}, DealTerms(), "spam", "4"),
    ({"written_for_creator": False}, TERMS, "deal", "5"),
    ({}, DealTerms(), "deal", "5"),
    ({"purpose": "other"}, DealTerms(), "spam", "6"),
])
def test_rules_without_signals(change, terms, label, rule):
    result = decide([], [], COLLAB.model_copy(update=change), terms)
    assert result.label == label and result.rule.startswith(rule)
