"""Google Gemini over plain HTTP. The free tier needs no credit card.

On the free tier Google may use what is sent to improve its products, so only made-up emails belong here.
"""
import os
import time
from typing import Any

import httpx

from .ai import AIUnavailable, T

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
# Free models are often busy, so the next one is tried. The one that answered last goes first.
MODELS = [m.strip() for m in (os.getenv("GEMINI_MODELS") or "gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-3.8-flash").split(",")]
ROUNDS, WAIT_SECONDS, TIMEOUT = 2, 3, 25
COPY_EXACTLY = """

When you copy something from the email, copy one unbroken passage character for character: "$900", not "$900 (cash)".
Never add labels, notes or your own words to a copied value.
For compensation, copy the words that state the amount or the product, such as "$900". Never write the type, such as "cash"."""


class _Busy(Exception):
    """This model cannot answer now, but another one may."""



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


def _send(model: str, request: dict) -> dict:
    headers = {"x-goog-api-key": os.environ["GEMINI_API_KEY"], "Api-Revision": "2026-05-20"}
    try:
        response = httpx.post(URL, json={"model": model} | request, headers=headers, timeout=TIMEOUT)
    except httpx.HTTPError as error:
        raise _Busy(f"{model} could not be reached ({type(error).__name__})") from error
    if response.status_code == 429:
        raise _Busy(f"the free limit of {model} is used up for now")
    if response.status_code >= 500:
        raise _Busy(f"{model} is busy")
    if response.is_error:
        raise AIUnavailable(f"Gemini answered {response.status_code}: {response.text[:300]}")
    return response.json()


def ask(system: str, content: str, shape: type[T], effort: str = "medium") -> T:
    schema = shape.model_json_schema()
    request = {
        "system_instruction": system + COPY_EXACTLY,
        "input": content,
        "response_format": {"type": "text", "mime_type": "application/json",
                            "schema": plain_schema(schema, schema.get("$defs", {}))},
        "generation_config": {"thinking_level": effort},
    }
    problems: list[str] = []
    for round_number in range(ROUNDS):
        if round_number:
            time.sleep(WAIT_SECONDS)
        for model in list(MODELS):
            try:
                answer = shape.model_validate_json(_answer(_send(model, request)))
            except _Busy as busy:
                problems.append(str(busy))
                continue
            except ValueError as error:  # includes an answer that does not fit the form
                raise AIUnavailable(f"Unreadable answer: {type(error).__name__}") from error
            MODELS.sort(key=lambda name: name != model)
            return answer
    raise AIUnavailable("Gemini is not available: " + "; ".join(dict.fromkeys(problems)))
