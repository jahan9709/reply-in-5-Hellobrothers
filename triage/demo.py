"""Build the online demo: python -m triage.demo  ->  docs/

The demo is the same screen without a server, an AI or any key. Everything it shows is worked out here by the
real code from the saved results, so the demo cannot decide anything differently from the app.
"""
import json
import shutil
from itertools import combinations
from pathlib import Path

from .feed import ANSWERED_BEFORE, PracticeEmails
from .files import inspect
from .inbox import Item, Saved, load_conversations, load_saved
from .pipeline import recheck_files
from .reply import GOALS, draft_reply, fixed_reply
from .signals import SIGNALS

ROOT = Path(__file__).resolve().parent.parent
REQUEST, CONTACT = "{{request}}", "{{contact}}"  # the browser puts what the visitor typed here
SAMPLE_FILE = ("s11", "Nordlane_brief.pdf")


def entry(row: Saved) -> dict:
    """One email with every reply a visitor can ask for."""
    result = row.result.model_copy(deep=True, update={"saved": True})
    deal = result.decision.model_copy(update={"label": "deal"})
    replies = {a: fixed_reply(row.email, result.terms, a, REQUEST).model_dump() for a in (*GOALS, "meeting", "call", "decline", "later")}
    for a in ("meeting", "call"):
        replies[f"{a}+contact"] = fixed_reply(row.email, result.terms, a, REQUEST, CONTACT).model_dump()
    if result.reply and result.reply.kind == "draft":
        replies["info"] = result.reply.model_dump()  # written by Claude in an earlier run
    locks = deal.locked_actions
    verify = {}
    for size in range(1, len(locks) + 1):
        for some in combinations(locks, size):
            decision = deal.model_copy(update={"locked_actions": list(some)})
            verify[",".join(some)] = draft_reply(row.email, decision, result.terms).model_dump()
    item = Item(email=row.email, received_at=0, result=result).view()
    item["result"]["reply"] = None
    return {"item": item, "replies": replies, "verify": verify}


def conversation(item: Item) -> dict:
    """An email from a sender who wrote twice, with what was already answered."""
    made = entry(Saved(email=item.email, result=item.result))
    result = made["item"]["result"]
    made["item"] = item.view() | {"result": result}
    return made


def build(out: Path) -> None:
    saved = load_saved(ROOT / "data" / "saved_results.jsonl")

    class Nothing:
        def view(self):
            return []

    talks = {item.email.id: item for item in load_conversations(ROOT / "data" / "conversations.jsonl")}
    for id, item in talks.items():
        item.received_at = item.received_at if id in ANSWERED_BEFORE else 0
    order = PracticeEmails(Nothing(), [row.email for row in saved.values()]
                           + [item.email for id, item in talks.items() if id not in ANSWERED_BEFORE])
    id, name = SAMPLE_FILE
    row = saved[id]
    checked = row.email.model_copy(update={"files": [inspect(name, (ROOT / "data" / "files" / name).read_bytes())]})
    with_file = entry(Saved(email=checked, result=recheck_files(checked, row.result)))
    data = {
        "signals": {code: {"title": s.title, "kind": s.kind.value} for code, s in SIGNALS.items()},
        "before": [conversation(talks[id]) for id in ANSWERED_BEFORE],
        "arriving": [conversation(talks[e.id]) if e.id in talks else entry(saved[e.id]) for e in order._emails],
        "checked": {id: with_file},
    }
    out.mkdir(exist_ok=True)
    (out / "data.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    (out / ".nojekyll").write_text("")
    for file in ("app.js", "style.css", "demo.js"):
        shutil.copy(ROOT / "web" / file, out / file)
    page = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    page = page.replace('"/web/', '"').replace("<title>Reply in 5</title>", "<title>Reply in 5, online demo</title>")
    page = page.replace('  <script src="app.js"', '  <script src="demo.js"></script>\n  <script src="app.js"')
    (out / "index.html").write_text(page, encoding="utf-8")
    print(f"{len(data['before'])} + {len(data['arriving'])} emails -> {out}")


if __name__ == "__main__":
    build(ROOT / "docs")
