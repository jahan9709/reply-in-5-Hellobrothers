"""One place that talks to Claude. No tools are given, so an email cannot make it act."""
import os
from functools import lru_cache
from typing import TypeVar

import anthropic
from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()
MODEL = os.getenv("CLAUDE_MODEL") or "claude-opus-5-5"
T = TypeVar("T", bound=BaseModel)


class ClaudeUnavailable(RuntimeError):
    """The email could not be read. It must be shown as unprocessed, never filed as spam."""


@lru_cache(maxsize=1)
def _client() -> anthropic.Anthropic:
    return anthropic.Anthropic(max_retries=3)


def ask(system: str, content: str, shape: type[T], effort: str = "medium") -> T:
    try:
        response = _client().beta.messages.parse(
            model=MODEL,
            max_tokens=16000,
            system=system,
            messages=[{"role": "user", "content": content}],
            output_format=shape,
            output_config={"effort": effort},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except (anthropic.AnthropicError, TypeError) as error:  # TypeError: no API key was set
        raise ClaudeUnavailable(str(error)) from error
    except ValueError as error:  # the answer did not match the requested shape
        raise ClaudeUnavailable(f"Unreadable answer: {error}") from error
    if response.stop_reason in ("refusal", "max_tokens") or response.parsed_output is None:
        raise ClaudeUnavailable(f"No usable answer ({response.stop_reason})")
    return response.parsed_output
