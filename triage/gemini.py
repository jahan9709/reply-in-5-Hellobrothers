"""Google Gemini over plain HTTP. The free tier needs no credit card.

On the free tier Google may use what is sent to improve its products, so only made-up emails belong here.
"""
import os
from typing import Any

import httpx
from pydantic import ValidationError

from .ai import AIUnavailable, T

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
MODEL = os.getenv("GEMINI_MODEL") or "gemini-3.8-flash"


def plain_schema(node: Any, defs: dict[str, Any]) -> Any:
    """Gemini does not list $ref as supported, and writes "text or nothing" as a list of types."""
    if isinstance(node, list):
        return [plain_schema(part, defs) for part in node]
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        return plain_schema(defs[node["$ref"].rsplit("/", 1)[1]], defs)
    node = {key: plain_schema(value, defs) for key, value in node.items() if key not in ("$defs", "title")}
    options = node.get("anyOf")
    if options and all(set(option) == {"type"} for option in options):
        del node["anyOf"]
        node["type"] = [option["type"] for option in options]
    return node


def _answer(reply: dict) -> str:
    if reply.get("status") != "completed":
        raise AIUnavailable(f"No usable answer ({reply.get('status')})")
    return "".join(block.get("text", "") for step in reply.get("steps", []) if step.get("type") == "model_output"
                   for block in step.get("content", []) if block.get("type") == "text")


def ask(system: str, content: str, shape: type[T], effort: str = "medium") -> T:
    schema = shape.model_json_schema()
    request = {
        "model": MODEL,
        "system_instruction": system,
        "input": content,
        "response_format": {"type": "text", "mime_type": "application/json",
                            "schema": plain_schema(schema, schema.get("$defs", {}))},
        "generation_config": {"thinking_level": effort},
    }
    headers = {"x-goog-api-key": os.environ["GEMINI_API_KEY"], "Api-Revision": "2026-05-20"}
    try:
        response = httpx.post(URL, json=request, headers=headers, timeout=90)
        if response.status_code == 429:
            raise AIUnavailable("The free Gemini limit is used up for now. Try again later")
        if response.is_error:
            raise AIUnavailable(f"Gemini answered {response.status_code}: {response.text[:300]}")
        return shape.model_validate_json(_answer(response.json()))
    except httpx.HTTPError as error:
        raise AIUnavailable(f"Gemini could not be reached ({type(error).__name__})") from error
    except (ValidationError, ValueError) as error:
        raise AIUnavailable(f"Unreadable answer: {type(error).__name__}") from error
