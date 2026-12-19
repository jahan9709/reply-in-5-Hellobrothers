"""Turn an Adaption export into test emails: python -m triage.adaption export.json data/name.jsonl

Adaption's answers are kept as `adaption_label`. They are a suggestion, not the truth:
`expected` starts as the same value and a person corrects it.
"""
import json
import re
import sys
from pathlib import Path

from .models import Creator, Email

HEADER = re.compile(
    r"Creator:\s*(?P<creator>.+?)\s*\nFrom:\s*(?P<sender>.+?)\s*\nSubject:\s*(?P<subject>.*?)\s*\n"
    r"Attachments:\s*(?P<files>.*?)\s*\nEarlier messages:\s*(?P<earlier>.*?)\s*\nBody:\s*(?P<body>.+)", re.S)
SIZES = {"": 1, "k": 1_000, "m": 1_000_000}


def _followers(text: str) -> int | None:
    match = re.search(r"([\d.,]+)\s*([km]?)", text, re.I)
    return int(float(match[1].replace(",", "")) * SIZES[match[2].lower()]) if match else None


def _blank(text: str) -> str:
    return "" if text.strip().lower() in ("none", "n/a", "-") else text.strip()


def read_email(id: str, prompt: str) -> Email:
    match = HEADER.search(prompt)
    if not match:
        raise ValueError(f"{id}: the prompt does not follow the email format")
    name, platform, niche, size = [part.strip() for part in match["creator"].split("|")]
    address = re.search(r"[^\s<>]+@[^\s<>]+", match["sender"])
    if not address:
        raise ValueError(f"{id}: no sender address")
    return Email(
        id=id,
        creator=Creator(name=name, platform=platform, niche=niche, followers=_followers(size)),
        from_name=match["sender"].replace(address[0], "").strip(" <>"),
        from_email=address[0],
        subject=match["subject"],
        attachments=[f.strip() for f in _blank(match["files"]).split(",") if f.strip()],
        earlier=_blank(match["earlier"]),
        body=match["body"].strip(),
    )


def read_answer(completion: str) -> dict:
    return json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", completion.strip()))


def convert(export: Path, out: Path, prefix: str) -> None:
    lines = []
    for number, row in enumerate(json.loads(export.read_text(encoding="utf-8")), 1):
        email = read_email(f"{prefix}{number:03}", row["enhanced_prompt"])
        label = read_answer(row["enhanced_completion"])["label"]
        lines.append(json.dumps(email.model_dump() | {"adaption_label": label, "expected": label}, ensure_ascii=False))
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(lines)} emails -> {out}")


if __name__ == "__main__":
    target = Path(sys.argv[2])
    convert(Path(sys.argv[1]), target, sys.argv[3] if len(sys.argv) > 3 else "a")
