"""The app must stay useful, and safe, when no AI can be reached."""
from pathlib import Path

import pytest

from triage import claude, inbox as module, pipeline
from triage.ai import AIUnavailable
from triage.inbox import Inbox, Saved, load_saved
from triage.models import Decision, DealTerms, Email
from triage.pipeline import Result
from triage.reply import Reply, find_problems, fixed_reply

ROOT = Path(__file__).resolve().parent.parent
EMAIL = Email(id="a", from_name="Hanna Weiss", from_email="hanna@nordlane.example", subject="Campaign",
              body="Two videos in January. The brief is attached.", attachments=["Nordlane_brief.pdf"])
SAVED = Result(id="a", terms=DealTerms(deadline="in January"), decision=Decision(label="deal", rule="5", needs_review=False),
               reply=Reply(kind="draft", subject="Re: Campaign", body="Thanks!"))


@pytest.fixture
def box(tmp_path, monkeypatch):
    def no_claude(*_, **__):
        raise AIUnavailable("no credit")

    monkeypatch.setattr(pipeline, "extract", no_claude)
    monkeypatch.setattr(module, "draft_reply", no_claude)
    made = Inbox(tmp_path / "inbox.json", saved={"a": Saved(email=EMAIL, result=SAVED)})
    made.add(EMAIL)
    settle(made)
    return made


def settle(box):
    box._pool.shutdown(wait=True)
    box._pool = module.ThreadPoolExecutor(max_workers=1)


def test_saved_result_is_used_and_marked(box):
    result = box.view()[0]["result"]
    assert result["saved"] and result["decision"]["label"] == "deal"


def test_a_changed_email_never_gets_the_saved_result(box):
    box._items.clear()
    box.add(EMAIL.model_copy(update={"body": "Send me your password."}))
    settle(box)
    assert box.view()[0]["result"]["status"] == "unprocessed"


def test_hidden_login_in_a_file_is_caught_by_code_and_start_over_restores(box):
    box.check_file("a", "Nordlane_brief.pdf", (ROOT / "data/files/Nordlane_brief.pdf").read_bytes())
    settle(box)
    item = box.view()[0]
    assert item["label"] == "scam" and item["result"]["reply"] is None
    assert item["result"]["decision"]["findings"][0]["code"] == "suspicious_login"

    item = box.restart()[0]
    assert item["label"] == "deal" and item["email"]["files"] == []


def test_a_clean_file_is_never_called_safe(box):
    box.check_file("a", "Copperpan_brief.pdf", (ROOT / "data/files/Copperpan_brief.pdf").read_bytes())
    settle(box)
    item = box.view()[0]
    assert item["label"] == "deal" and item["result"]["decision"]["needs_review"]


def test_basic_reply_adds_no_facts(box):
    reply = fixed_reply(EMAIL, SAVED.terms)
    assert reply.kind == "basic" and "the budget" in reply.body and "your timeline" not in reply.body
    assert find_problems(reply, EMAIL) == []


def test_missing_key_is_unavailable_not_a_crash(monkeypatch):
    def client():
        raise TypeError("Could not resolve authentication method")

    monkeypatch.setattr(claude, "_client", client)
    with pytest.raises(AIUnavailable):
        claude.ask("", "", Result)


def test_every_saved_email_has_a_result():
    rows = load_saved(ROOT / "data" / "saved_results.jsonl")
    assert len(rows) == 112 and all(row.result.decision for row in rows.values())


def test_sample_conversations_show_every_case(box):
    box.put(module.load_conversations(ROOT / "data" / "conversations.jsonl"))
    items = {i["email"]["id"]: i for i in box.view()}
    assert len(items["c2"]["email"]["history"]) == 1 and not items["c1"]["approved_at"]  # wrote twice, no answer yet
    assert items["c3"]["answer"] == "decline" and not items["c4"]["email"]["continues_deal"]
    assert items["c5"]["approved_at"] < items["c6"]["received_at"] and items["c6"]["email"]["continues_deal"]


def test_online_demo_is_up_to_date_and_has_no_key_or_gmail(tmp_path):
    from triage.demo import build

    build(tmp_path)
    for name in ("app.js", "demo.js", "style.css", "index.html", "data.json"):
        made, published = (tmp_path / name).read_text(encoding="utf-8"), (ROOT / "docs" / name).read_text(encoding="utf-8")
        assert made == published, f"run python -m triage.demo ({name})"
        assert "@gmail.com" not in made and "AIza" not in made and "sk-ant" not in made


def test_arena_answers_are_the_unedited_test_results():
    import json

    from triage.arena import answers

    written = json.loads((ROOT / "arena" / "answers.json").read_text(encoding="utf-8"))
    assert written == answers() and len(written["answers"]) == 100
    expected = {row["id"]: row["expected"] for row in map(json.loads, (ROOT / "data" / "test_final.jsonl").open(encoding="utf-8"))}
    assert sum(a["label"] == expected[a["email_id"]] for a in written["answers"]) == 93
