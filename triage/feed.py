"""Emails that keep arriving between Start and Stop.

The source is any function that returns the next new email, or None when there is none left.
Today that is a set of made-up practice emails with saved results, so it costs nothing.
Gmail (gmail.py) is plugged in the same way, with `endless=True`: it waits for more.
"""
import random
from collections.abc import Callable
from threading import Event, Lock, Thread

from .inbox import Inbox
from .models import Email


# These arrive first, so a visitor soon sees one of everything. c3 and c5 were answered before and are already there.
FIRST = ("s01", "c1", "s05", "s02", "c2", "c4", "s11", "c6", "s07", "s03", "s04", "s06", "s08", "s09", "s10")
ANSWERED_BEFORE = ("c3", "c5")


class PracticeEmails:
    def __init__(self, inbox: Inbox, emails: list[Email]):
        self._inbox = inbox
        self._emails = list(emails)
        random.Random(5).shuffle(self._emails)  # mixed, but in the same order every time
        self._emails.sort(key=lambda email: FIRST.index(email.id) if email.id in FIRST else len(FIRST))
        self.ids = {email.id for email in self._emails}

    def __call__(self) -> Email | None:
        present = {item["email"]["id"] for item in self._inbox.view()}
        return next((email for email in self._emails if email.id not in present), None)


class Feed:
    def __init__(self, inbox: Inbox, next_email: Callable[[], Email | None], seconds: float | tuple[float, float] = 8, endless: bool = False):
        self._endless = endless
        self.problem: str | None = None  # why it stopped by itself
        self._inbox, self._next_email, self._seconds = inbox, next_email, seconds
        self._lock = Lock()
        self._stop: Event | None = None  # set while emails are arriving

    @property
    def running(self) -> bool:
        return self._stop is not None

    def start(self) -> None:
        with self._lock:
            if self._stop is None:
                self._stop, self.problem = Event(), None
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
                    if self._endless:
                        stop.wait(self._seconds)
                        continue
                    break
                with self._lock:  # nothing may arrive after stop() has returned
                    if stop.is_set():
                        break
                    self._inbox.add(email)
                stop.wait(random.uniform(*self._seconds) if isinstance(self._seconds, tuple) else self._seconds)
        except Exception as error:  # shown on the screen instead of stopping silently
            self.problem = str(error)
        finally:
            with self._lock:
                if self._stop is stop:
                    self._stop = None
