import json

import httpx
import pytest

from triage import ai, gemini
from triage.extract import Extraction
from triage.reply import Draft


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
    assert seen["json"]["system_instruction"] == "rules" and seen["json"]["input"] == "email"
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


def test_form_has_no_references_left():
    schema = Extraction.model_json_schema()
    plain = gemini.plain_schema(schema, schema["$defs"])
    assert "$ref" not in json.dumps(plain) and "$defs" not in plain
    assert plain["properties"]["signals"]["items"]["properties"]["host"]["type"] == ["string", "null"]
    assert plain["properties"]["terms"]["properties"]["usd_per_deliverable"]["type"] == ["number", "null"]
