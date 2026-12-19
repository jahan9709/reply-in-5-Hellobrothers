import json

import httpx
import pytest

from triage import ai, gemini
from triage.extract import Extraction
from triage.reply import Draft


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(gemini, "WAIT_SECONDS", 0)
    monkeypatch.setattr(gemini, "MODELS", ["first", "second"])


def steps(text):
    return [{"type": "thought", "content": []}, {"type": "model_output", "content": [{"type": "text", "text": text}]}]


def test_gemini_is_used_when_its_key_is_set(monkeypatch):
    seen = {}

    def post(url, **request):
        seen.update(request)
        return httpx.Response(200, json={"status": "completed", "steps": steps('{"subject": "Re: Hi", "body": "Thanks"}')})

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(gemini.httpx, "post", post)
    assert ai.name() == "Gemini" and ai.ask("rules", "email", Draft).body == "Thanks"
    assert seen["json"]["system_instruction"].startswith("rules") and seen["json"]["input"] == "email"
    assert "test-key" not in json.dumps(seen["json"])


@pytest.mark.parametrize("status, body", [
    (429, {}),
    (400, {"error": "bad"}),
    (200, {"status": "incomplete", "steps": []}),
    (200, {"status": "completed", "steps": steps("not json")}),
])
def test_any_failure_means_unread(monkeypatch, status, body):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(gemini.httpx, "post", lambda url, **_: httpx.Response(status, json=body))
    with pytest.raises(ai.AIUnavailable):
        ai.ask("rules", "email", Draft)


def test_busy_model_is_skipped_and_the_working_one_goes_first_next_time(monkeypatch):
    asked = []

    def post(url, json, **_):
        asked.append(json["model"])
        if json["model"] == "first":
            return httpx.Response(503, json={})
        return httpx.Response(200, json={"status": "completed", "steps": steps('{"subject": "Re: Hi", "body": "Thanks"}')})

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(gemini.httpx, "post", post)
    ai.ask("rules", "email", Draft)
    ai.ask("rules", "email", Draft)
    assert asked == ["first", "second", "second"]


def test_form_has_no_references_left():
    schema = Extraction.model_json_schema()
    plain = gemini.plain_schema(schema, schema["$defs"])
    assert "$ref" not in json.dumps(plain) and "$defs" not in plain
    assert plain["properties"]["signals"]["items"]["properties"]["host"]["type"] == ["string", "null"]
    assert plain["properties"]["terms"]["properties"]["usd_per_deliverable"]["type"] == ["number", "null"]
