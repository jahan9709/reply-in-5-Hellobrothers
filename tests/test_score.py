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


def test_screen_numbers_match_the_recorded_final_test():
    from pathlib import Path

    from triage.inbox import load_saved
    from triage.score import compare

    data = Path(__file__).resolve().parent.parent / "data"
    score = compare(data / "test_final.jsonl", {id: row.result for id, row in load_saved(data / "saved_results.jsonl").items()})
    assert (score["correct"], score["total"], score["marked"]) == (93, 100, 12)
    assert score["table"]["scam"] == {"deal": 1, "spam": 1, "scam": 38}
    assert len(score["mistakes"]) == 7 and all(m["marked"] for m in score["mistakes"])
