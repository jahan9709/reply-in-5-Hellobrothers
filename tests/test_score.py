import pytest

from triage.score import report, worst_case


@pytest.mark.parametrize("misses, total, limit", [(0, 10, .259), (0, 25, .113), (1, 30, .149), (5, 5, 1.0)])
def test_worst_case(misses, total, limit):
    assert worst_case(misses, total) == pytest.approx(limit, abs=.001)


def test_report_counts_the_two_costly_mistakes():
    def row(expected, got):
        return {"id": "x", "expected": expected, "got": got, "review": got is None}
    text = report([row("scam", "deal"), row("scam", "scam"), row("deal", "spam"), row("deal", None)])
    assert "Correct: 1 of 4" in text and "Sent to a person: 1 of 4" in text
    assert "Scams called a deal: 1 of 2" in text and "Deals thrown away: 1 of 2" in text
