"""Grade the assistant: python -m triage.score data/test.jsonl

Each line is an email plus `expected`, the label a person agreed with.
"""
import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from math import comb
from pathlib import Path

from .models import Email
from .pipeline import Result, process

LABELS = ("deal", "spam", "scam")


def worst_case(misses: int, total: int) -> float:
    """Highest true miss rate that still fits the result (one-sided 95% limit)."""
    if misses >= total:
        return 1.0
    low, high = misses / total, 1.0
    for _ in range(40):
        rate = (low + high) / 2
        chance = sum(comb(total, k) * rate**k * (1 - rate) ** (total - k) for k in range(misses + 1))
        low, high = (rate, high) if chance > 0.05 else (low, rate)
    return high


def report(rows: list[dict]) -> str:
    """rows: id, expected, got (None when the email could not be read), review."""
    counts = Counter((r["expected"], r["got"] or "unread") for r in rows)
    lines = [f"{'expected':<10}" + "".join(f"{name:>8}" for name in (*LABELS, "unread", "total"))]
    for expected in LABELS:
        total = sum(n for (e, _), n in counts.items() if e == expected)
        if total:
            cells = [counts[expected, got] for got in (*LABELS, "unread")]
            lines.append(f"{expected:<10}" + "".join(f"{n:>8}" for n in (*cells, total)))

    right = sum(r["got"] == r["expected"] for r in rows)
    lines += ["", f"Correct: {right} of {len(rows)}", f"Sent to a person: {sum(r['review'] for r in rows)} of {len(rows)}"]
    scams = sum(r["expected"] == "scam" for r in rows)
    if scams:
        missed = counts["scam", "deal"]
        lines.append(f"Scams called a deal: {missed} of {scams} (true rate could be up to {worst_case(missed, scams):.0%})")
    deals = sum(r["expected"] == "deal" for r in rows)
    if deals:
        lost = counts["deal", "scam"] + counts["deal", "spam"]
        lines.append(f"Deals thrown away: {lost} of {deals} (true rate could be up to {worst_case(lost, deals):.0%})")
    return "\n".join(lines)


def compare(answers: Path, results: dict[str, Result]) -> dict:
    """The numbers for the screen, counted from the saved answers so they cannot drift from them."""
    rows = [json.loads(line) for line in answers.read_text(encoding="utf-8").splitlines() if line.strip()]
    table = {expected: dict.fromkeys(LABELS, 0) for expected in LABELS}
    marked, mistakes = 0, []
    for row in rows:
        decision = results[row["id"]].decision
        table[row["expected"]][decision.label] += 1
        marked += decision.needs_review
        if decision.label != row["expected"]:
            mistakes.append({"subject": row["subject"], "expected": row["expected"], "got": decision.label,
                             "marked": decision.needs_review})
    return {"total": len(rows), "correct": len(rows) - len(mistakes), "marked": marked, "table": table,
            "mistakes": mistakes}


def main(path: Path) -> None:
    data = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda row: process(Email.model_validate(row), with_reply=False), data))
    rows = [{"id": r.id, "expected": d["expected"], "got": r.decision.label if r.decision else None,
             "review": r.decision is None or r.decision.needs_review} for d, r in zip(data, results)]
    print(report(rows))

    for d, row, result in zip(data, rows, results):
        if row["got"] != row["expected"]:
            why = ", ".join(f.code for f in result.decision.findings) if result.decision else result.error
            print(f"\n{row['id']}: expected {row['expected']}, got {row['got']} ({why or 'no signals'})\n  {d['subject']}")
    out = Path("out") / f"{path.stem}_score.jsonl"
    out.parent.mkdir(exist_ok=True)
    out.write_text("".join(r.model_dump_json() + "\n" for r in results), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
