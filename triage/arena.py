"""Write arena/answers.json: python -m triage.arena

No official Arena inputs or format were published, so these are the assistant's real answers from test 4:
100 emails it had not seen before. Nothing is corrected afterwards, mistakes included.
"""
import json
from pathlib import Path

from .inbox import load_saved
from .signals import SIGNALS

ROOT = Path(__file__).resolve().parent.parent
NOTE = ("No official Arena inputs or format were published. This is our own format. "
        "The answers are the unedited results of test 4, including 7 mistakes. See arena/README.md.")


def answers() -> dict:
    saved = load_saved(ROOT / "data" / "saved_results.jsonl")
    rows = []
    for line in (ROOT / "data" / "test_final.jsonl").read_text(encoding="utf-8").splitlines():
        result = saved[json.loads(line)["id"]].result
        decision = result.decision
        rows.append({
            "email_id": result.id,
            "label": decision.label,
            "needs_review": decision.needs_review,
            "review_reasons": decision.review_reasons,
            "evidence": [{"signal": f.code, "meaning": SIGNALS[f.code].title, "quote": f.quote, "status": f.status}
                         for f in decision.findings],
            "locked_actions": decision.locked_actions,
            "terms": result.terms.model_dump(),
            "reply": result.reply.body if result.reply else None,
        })
    return {"format": "reply-in-5/1", "track": "Reply in 5 minutes", "note": NOTE,
            "input": "data/test_final.jsonl", "model": "claude-opus-5-5", "answers": rows}


if __name__ == "__main__":
    out = ROOT / "arena" / "answers.json"
    out.write_text(json.dumps(answers(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(answers()['answers'])} answers -> {out}")
