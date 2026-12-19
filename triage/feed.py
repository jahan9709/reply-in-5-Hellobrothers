"""Emails that keep arriving between Start and Stop.

The source is any function that returns the next new email, or None when there is none left.
Today that is a set of made-up practice emails. A real inbox can be plugged in the same way.
"""
import random
from collections.abc import Callable
from pathlib import Path
from threading import Event, Lock, Thread

from .inbox import Inbox
from .models import Email


class PracticeEmails:
    def __init__(self, inbox: Inbox, files: list[Path]):
        self._inbox = inbox
        lines = [line for file in files for line in file.read_text(encoding="utf-8").splitlines() if line.strip()]
        self._emails = [Email.model_validate_json(line) for line in lines]
        random.Random(5).shuffle(self._emails)  # mixed, but in the same order every time
        self.ids = {email.id for email in self._emails}

    def __call__(self) -> Email | None:
        present = {item["email"]["id"] for item in self._inbox.view()}
        return next((email for email in self._emails if email.id not in present), None)


class Feed:
    def __init__(self, inbox: Inbox, next_email: Callable[[], Email | None], seconds: float = 15):
        self._inbox, self._next_email, self._seconds = inbox, next_email, seconds
        self._lock = Lock()
        self._stop: Event | None = None  # set while emails are arriving

    @property
    def running(self) -> bool:
        return self._stop is not None

    def start(self) -> None:
        with self._lock:
            if self._stop is None:
                self._stop = Event()
                Thread(target=self._run, args=(self._stop,), daemon=True).start()

    def stop(self) -> None:
        with self._lock:
            if self._stop:
                self._stop.set()
                self._stop = None

    def _run(self, stop: Event) -> None:
        try:
            while not stop.is_set():
                email = self._next_email()
                if email is None:
                    break
                with self._lock:  # nothing may arrive after stop() has returned
                    if stop.is_set():
                        break
                    self._inbox.add(email)
                stop.wait(self._seconds)
        finally:
            with self._lock:
                if self._stop is stop:
                    self._stop = None
