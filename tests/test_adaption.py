import pytest

from triage.adaption import read_answer, read_email

PROMPT = """Creator: Jax Rivera | TikTok | Tech | {size}
From: {sender}
Subject: Hello
Attachments: brief.pdf, kit.zip
Earlier messages: none
Body:
Hi Jax,
line two"""


@pytest.mark.parametrize("size, expected", [("850K", 850_000), ("2.4M followers", 2_400_000), ("90,000 followers", 90_000)])
def test_follower_formats(size, expected):
    assert read_email("x", PROMPT.format(size=size, sender="A <a@b.example>")).creator.followers == expected


@pytest.mark.parametrize("sender", ["Dana Reed <dana@b.example>", "Dana Reed dana@b.example"])
def test_sender_formats(sender):
    email = read_email("x", PROMPT.format(size="1K", sender=sender))
    assert (email.from_name, email.from_email, email.earlier) == ("Dana Reed", "dana@b.example", "")
    assert email.attachments == ["brief.pdf", "kit.zip"] and email.body == "Hi Jax,\nline two"


def test_answer_inside_a_code_block():
    assert read_answer('```json\n{"label": "scam"}\n```') == {"label": "scam"}
