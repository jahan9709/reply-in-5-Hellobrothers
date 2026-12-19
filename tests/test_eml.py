import pytest

from tests.make_files import ORIGINAL
from triage.checks import check_headers, check_links, has_hidden_text
from triage.eml import failed_checks, read_eml
from triage.models import Creator, Email, Link


def codes(findings):
    return [f.code for f in findings]


def test_original_email_keeps_what_the_reader_cannot_see():
    email = read_eml("e", ORIGINAL, Creator(name="Mia"))
    assert (email.from_name, email.from_email) == ("Copperpan Partnerships", "team@copperpan.example")
    assert email.reply_to == "deals@quickreply.example" and email.failed_checks == ["DMARC"]
    assert email.links == [Link(text="www.copperpan.example/brief", url="https://creator-unlock.example/a")]
    assert "verified" in email.hidden_text and "verified" not in email.body
    assert codes(check_headers(email)) == ["reply_to_mismatch", "failed_authentication"]
    assert codes(check_links(email)) == ["link_mismatch"] and has_hidden_text(email)


def test_a_fake_result_further_down_does_not_count():
    data = b"Authentication-Results: mx.example; dmarc=pass\nAuthentication-Results: x; dmarc=fail\nFrom: a@b.example\n\nhi"
    assert read_eml("e", data, Creator()).failed_checks == []


def test_header_words():
    assert failed_checks("mx; spf=pass; dkim=none; dmarc=fail (p=none)") == ["DMARC"]


@pytest.mark.parametrize("text, url, expected", [
    ("www.copperpan.example", "https://shop.copperpan.example/x", []),
    ("See the brief", "https://anything.example", []),  # ordinary words promise no address
    ("copperpan.example", "https://copperpan.example.evil.example", ["link_mismatch"]),
    ("the brief", "https://short.example/x", ["masked_link"]),
    ("the brief", "http://192.168.10.4/login", ["masked_link"]),
])
def test_links(text, url, expected):
    email = Email(id="t", from_email="a@b.example", body="hi", links=[Link(text=text, url=url)])
    assert codes(check_links(email)) == expected


def test_not_an_email_file():
    with pytest.raises(ValueError):
        read_eml("e", b"just some text", Creator())
