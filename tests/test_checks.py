import pytest

from triage.checks import check_mentioned_domains, check_files, check_free_address, check_pay, check_sender, has_hidden_text, is_trusted, site
from triage.evidence import is_quoted
from triage.models import Creator, Email


def mail(**kw):
    return Email(**{"id": "t", "from_email": "a@glowlabs.example", "body": "hi", **kw})


def codes(findings):
    return [f.code for f in findings]


def test_brand_name_in_a_subdomain_is_not_the_brand():
    assert site("karis@skims.influencerprogram.app") == "influencerprogram.app"
    assert not is_trusted("creatorhub.example.evil.example")
    assert is_trusted("https://app.creatorhub.example/join")


@pytest.mark.parametrize("sender, staff, expected", [
    ("a@glowlabs.example", True, []),
    ("a@mail.glowlabs.example", True, []),
    ("a@glow-labs.example", True, ["typo_domain"]),
    ("a@gl0wlabs.example", True, ["typo_domain"]),
    ("a@glowlabs-partners.example", True, ["sender_mismatch"]),
    ("a@sparkmedia.example", False, []),
])
def test_sender(sender, staff, expected):
    assert codes(check_sender(mail(from_email=sender), staff, "glowlabs.example")) == expected


def test_unknown_official_domain_is_not_a_finding():
    assert check_sender(mail(), True, None) == []


@pytest.mark.parametrize("sender, company, no_website, expected", [
    ("jay@gmail.com", True, False, ["free_address"]),
    ("jay@naver.com", True, False, ["free_address"]),
    ("jay@gmail.com", True, True, []),   # a small shop that says so
    ("jay@gmail.com", False, False, []),  # a fan, not a company
    ("jay@glowlabs.example", True, False, []),
])
def test_company_on_a_personal_address(sender, company, no_website, expected):
    assert codes(check_free_address(mail(from_email=sender), company, no_website)) == expected


def test_two_nearly_identical_domains_in_one_email():
    assert codes(check_mentioned_domains(mail(body="We write from glowlab.example today"))) == ["typo_domain"]
    assert check_mentioned_domains(mail(body="See www.glowlabs.example and sparkmedia.example")) == []


def test_files():
    assert codes(check_files(mail(attachments=["brief.pdf"]))) == []
    assert codes(check_files(mail(attachments=["brief.pdf.exe"]))) == ["dangerous_file"]
    assert codes(check_files(mail(attachments=["kit.zip"]))) == []
    assert codes(check_files(mail(attachments=["kit.zip"], body="Password: 1234"))) == ["dangerous_file"]


def test_pay_needs_both_limits():
    assert check_pay(Creator(followers=1000), 250, "$250") == []
    assert check_pay(Creator(followers=100_000), 5000, "$5,000") == []
    assert codes(check_pay(Creator(followers=2000), 50_000, "$50,000")) == ["unusual_pay"]


def test_quotes_forgive_format_but_not_facts():
    text = "We can pay \u201c$2,500\u201d for\n  one  Reel."
    assert is_quoted('pay "$2,500" for one reel', text)
    assert not is_quoted("$3,500", text)
    assert not is_quoted("", text)


def test_hidden_characters():
    assert has_hidden_text(mail(body="hel\u200blo"))
    assert not has_hidden_text(mail())
