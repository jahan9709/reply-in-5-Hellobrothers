"""Which AI reads the email: Gemini when GEMINI_API_KEY is set, otherwise Claude.

Both get the same instructions and must fill in the same form. Neither is given any tools,
so an email cannot make them act.
"""
import os
from typing import TypeVar

from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()
T = TypeVar("T", bound=BaseModel)


class AIUnavailable(RuntimeError):
    """The email could not be read. It must be shown as unprocessed, never filed as spam."""


def name() -> str:
    return "Gemini" if os.getenv("GEMINI_API_KEY") else "Claude"


def ask(system: str, content: str, shape: type[T], effort: str = "medium") -> T:
    from . import claude, gemini

    return (gemini if name() == "Gemini" else claude).ask(system, content, shape, effort)
