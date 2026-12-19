"""python -m triage data/samples.jsonl  ->  prints a summary, writes out/results.jsonl"""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .models import Email
from .pipeline import process


def main() -> None:
    parser = argparse.ArgumentParser(description="Triage a file of emails, one JSON object per line.")
    parser.add_argument("file", type=Path)
    parser.add_argument("--out", type=Path, default=Path("out/results.jsonl"))
    parser.add_argument("--no-reply", action="store_true", help="skip reply drafts")
    args = parser.parse_args()

    rows = [json.loads(line) for line in args.file.read_text(encoding="utf-8").splitlines() if line.strip()]
    emails = [Email.model_validate(row) for row in rows]
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(lambda e: process(e, with_reply=not args.no_reply), emails))

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("".join(r.model_dump_json() + "\n" for r in results), encoding="utf-8")

    for row, result in zip(rows, results):
        if not result.decision:
            print(f"{result.id}  UNPROCESSED  {result.error}")
            continue
        d, expected = result.decision, row.get("expected")
        mark = "" if not expected else ("ok   " if d.label == expected else "WRONG")
        signals = ", ".join(f.code for f in d.findings) or "-"
        print(f"{result.id}  {mark} {d.label:<5} review={d.needs_review!s:<5} {result.seconds:>5}s  {signals}")


if __name__ == "__main__":
    main()
