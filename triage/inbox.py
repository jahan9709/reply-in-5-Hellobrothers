"""The manager's inbox: what arrived, what was decided, and what a person has approved."""
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import RLock

from pydantic import BaseModel, Field

from .ai import AIUnavailable
from .evidence import normalize
from .files import inspect
from .models import Email, Label, Message
from .pipeline import Result, process, recheck_files
from .reply import Answer, Draft, Reply, draft_reply, find_problems, fixed_reply


NEEDS_REQUEST = ("negotiate", "date", "meeting", "call")


class Refused(ValueError):
    """The action is not allowed. The message is shown to the manager."""


class Verification(BaseModel):
    """Who a manager contacted before unlocking one action."""

    action: str
    person: str
    contact: str
    at: float


class Saved(BaseModel):
    """An email and what Claude really answered in an earlier run."""

    email: Email
    result: Result


def load_saved(file: Path) -> dict[str, Saved]:
    lines = file.read_text(encoding="utf-8").splitlines() if file.exists() else []
    return {row.email.id: row for row in map(Saved.model_validate_json, filter(str.strip, lines))}


class Item(BaseModel):
    email: Email
    received_at: float
    result: Result | None = None
    before_files: Result | None = None  # the reading from before a file was added
    corrected_label: Label | None = None
    verifications: list[Verification] = Field(default_factory=list)
    answer: Answer | None = None  # the manager decides first, then a reply is written
    request: str = ""  # the pay, date or meeting time the manager wants to ask for
    contact: str = ""  # the meeting link or phone number the manager wants to share
    meeting_at: float | None = None  # the proposed time. The sender has not confirmed it
    remind_at: float | None = None  # put aside until then
    reply: Reply | None = None
    approved_at: float | None = None
    approved_text: str | None = None

    @property
    def label(self) -> Label | None:
        if self.corrected_label:
            return self.corrected_label
        return self.result.decision.label if self.result and self.result.decision else None

    def open_locks(self) -> list[str]:
        if not (self.result and self.result.decision):
            return []
        done = {v.action for v in self.verifications}
        return [a for a in self.result.decision.locked_actions if a not in done]

    def view(self) -> dict:
        return self.model_dump() | {"label": self.label, "open_locks": self.open_locks()}


def load_conversations(file: Path) -> list[Item]:
    """Made-up senders who wrote twice. Their times are saved as seconds before now."""
    return [Item.model_validate_json(line) for line in file.read_text(encoding="utf-8").splitlines() if line.strip()]


def _same_message(one: Email, other: Email) -> bool:
    """The conversation around a sample may differ, the message itself may not."""
    around = {"history", "earlier", "continues_deal"} if one.history or one.id.startswith("c") else {"continues_deal"}
    return one.model_dump(exclude=around) == other.model_dump(exclude=around)


class Inbox:
    def __init__(self, store: Path, seed: Path | None = None, saved: dict[str, Saved] | None = None):
        self._store = store
        self._saved = saved or {}
        self._lock = RLock()
        self._pool = ThreadPoolExecutor(max_workers=4)
        self._items: dict[str, Item] = {}
        if store.exists():
            saved = json.loads(store.read_text(encoding="utf-8"))
            self._items = {row["email"]["id"]: Item.model_validate(row) for row in saved}
        elif seed and seed.exists():
            for line in seed.read_text(encoding="utf-8").splitlines():
                email = Email.model_validate_json(line)
                self._items[email.id] = Item(email=email, received_at=time.time())
        for item in self._items.values():
            if item.result is None:
                self._pool.submit(self._process, item.email.id)

    def view(self) -> list[dict]:
        with self._lock:
            return [item.view() for item in self._items.values()]

    def add(self, email: Email) -> dict:
        with self._lock:
            if email.id in self._items:
                raise Refused("This email is already in the inbox")
            email = self._continue_conversation(email)
            item = self._items[email.id] = Item(email=email, received_at=time.time())
            self._save()
        self._pool.submit(self._process, email.id)
        return item.view()

    def _continue_conversation(self, email: Email) -> Email:
        """Connect an email to what the same sender wrote before. The address must be exactly the same and not be
        faked. Only a deal we answered with a yes makes the new email a deal too."""
        if email.failed_checks:
            return email
        before = [item for item in self._items.values()
                  if item.email.from_email.casefold() == email.from_email.casefold() and not item.email.failed_checks]
        answered = [item for item in before
                    if item.approved_at and item.label == "deal" and item.answer not in ("decline", "later")]
        since = max((item.approved_at for item in before if item.approved_at), default=0)
        waiting = [Message(ours=False, name=item.email.from_name, text=item.email.body) for item in before
                   if not item.approved_at and item.label not in ("scam", "spam") and item.received_at >= since]
        history = waiting
        if answered:
            last = max(answered, key=lambda item: item.approved_at)
            history = [*last.email.history, Message(ours=False, name=last.email.from_name, text=last.email.body),
                       Message(ours=True, text=last.approved_text), *waiting]
        if history and not email.history and not email.earlier:
            email = email.with_history(history)
        return email.model_copy(update={"continues_deal": True}) if answered else email

    def _add_to_later_emails(self, answered: Item) -> None:
        """We answered an earlier email in a conversation: put the answer into the emails that came after it."""
        theirs = answered.email
        for item in self._items.values():
            history = item.email.history
            at = next((n for n, m in enumerate(history) if not m.ours and m.text == theirs.body), None)
            if (item is answered or item.approved_at or at is None
                    or item.email.from_email.casefold() != theirs.from_email.casefold()):
                continue
            history = [*history[:at + 1], Message(ours=True, text=answered.approved_text), *history[at + 1:]]
            yes = answered.answer not in ("decline", "later")
            item.email = item.email.with_history(history).model_copy(
                update={"continues_deal": item.email.continues_deal or yes})
            item.answer = item.reply = None  # written before this answer existed

    def check_file(self, id: str, name: str, data: bytes) -> dict:
        """Inspect one attachment, then read the whole email again with what was found."""
        item = self._read_item(id)
        if item.approved_at:
            raise Refused("The reply is already approved")
        report = inspect(name, data)
        with self._lock:
            files = [f for f in item.email.files if f.name != name] + [report]
            names = list(dict.fromkeys([*item.email.attachments, name]))
            item.email = item.email.model_copy(update={"files": files, "attachments": names})
            item.before_files = item.before_files or item.result
            item.result = item.corrected_label = item.answer = item.reply = None
            self._save()
        self._pool.submit(self._process, id)
        return item.view()

    def verify(self, id: str, action: str, person: str, contact: str) -> dict:
        """Unlock one action. The contact must not come from the email being checked."""
        person, contact = person.strip(), contact.strip()
        if len(person) < 2 or len(contact) < 5:
            raise Refused("Enter who you spoke to and the contact you used")
        with self._lock:
            item = self._read_item(id)
            if action not in item.open_locks():
                raise Refused("This action is not locked")
            if normalize(contact) in normalize(item.email.full_text()):
                raise Refused("That contact is in the email itself. Find one on the company's official website")
            item.verifications.append(Verification(action=action, person=person, contact=contact, at=time.time()))
            self._save()
        if item.answer and not item.open_locks():
            self._write_reply(item)
        return item.view()

    def correct(self, id: str, label: Label) -> dict:
        with self._lock:
            item = self._read_item(id)
            if item.approved_at:
                raise Refused("The reply is already approved")
            item.corrected_label = None if label == item.result.decision.label else label
            item.answer = item.reply = None
            self._save()
        return item.view()

    def answer(self, id: str, answer: Answer | None, request: str = "", contact: str = "",
               meeting_at: float | None = None) -> dict:
        """What the manager decided. Only then is a reply written. None takes the answer back."""
        request = request.strip()
        if answer in NEEDS_REQUEST and not request:
            raise Refused("Write what you want to ask for")
        with self._lock:
            item = self._read_item(id)
            if item.approved_at:
                raise Refused("The reply is already approved")
            if item.label != "deal":
                raise Refused("Only a deal gets a reply")
            talk = answer in ("meeting", "call")
            item.answer, item.reply = answer, None
            item.request = request if answer in NEEDS_REQUEST else ""
            item.contact, item.meeting_at = (contact.strip(), meeting_at) if talk else ("", None)
            self._save()
        if answer:
            self._write_reply(item)
        return item.view()

    def remind(self, id: str, at: float | None) -> dict:
        """Put an email aside until `at`. None brings it back now."""
        with self._lock:
            item = self._read_item(id)
            if at is not None and at <= time.time():
                raise Refused("Choose a time in the future")
            if item.approved_at:
                raise Refused("This email is already answered")
            item.remind_at = at
            self._save()
            return item.view()

    def approve(self, id: str, text: str, checked: bool) -> dict:
        """Record the approval. Edits are checked again, because people also make slips."""
        with self._lock:
            item = self._read_item(id)
            if item.label != "deal" or not item.reply:
                raise Refused("Only a deal with a draft can be approved")
            if not text.strip():
                raise Refused("The reply is empty")
            problems = find_problems(Draft(subject=item.reply.subject, body=text), item.email, f"{item.request}\n{item.contact}")
            if problems and not checked:
                raise Refused("; ".join(problems))
            item.approved_at, item.approved_text, item.remind_at = time.time(), text, None
            self._add_to_later_emails(item)
            self._save()
            return item.view()

    def restart(self, remove: set[str] = frozenset()) -> list[dict]:
        """Start the demo over: no approvals, no checked files, the clock at zero, `remove` taken out."""
        with self._lock:
            self._items = {id: item for id, item in self._items.items() if id not in remove}
            for item in self._items.values():
                item.received_at = time.time()
                item.corrected_label = item.approved_at = item.approved_text = item.answer = item.reply = None
                item.request = item.contact = ""
                item.meeting_at = item.remind_at = None
                item.verifications = []
            with_files = [i for i in self._items.values() if i.email.files]
            for item in with_files:
                item.email = item.email.model_copy(update={"files": []})
                item.result, item.before_files = item.before_files, None
            self._save()
        for item in with_files:
            if item.result is None:
                self._pool.submit(self._process, item.email.id)
        return self.view()

    def put(self, items: list[Item]) -> None:
        """Place finished sample conversations in the inbox, as if they happened just before now."""
        with self._lock:
            senders = {item.email.from_email for item in items}
            self._items = {id: item for id, item in self._items.items() if item.email.from_email not in senders}
            for item in items:
                item = item.model_copy(deep=True)
                item.received_at += time.time()
                item.approved_at = item.approved_at and item.approved_at + time.time()
                self._items[item.email.id] = item
            self._save()

    def _read_item(self, id: str) -> Item:
        item = self._items[id]
        if not (item.result and item.result.decision):
            raise Refused("This email has not been read yet")
        return item

    def _process(self, id: str) -> None:
        item = self._items.get(id)
        if item is None:  # removed while waiting its turn
            return
        saved = self._saved.get(id)
        if saved and _same_message(saved.email, item.email):
            result = saved.result.model_copy(deep=True, update={"saved": True})
        else:
            result = process(item.email, with_reply=False)
            if not result.decision and item.before_files:
                result = recheck_files(item.email, item.before_files)
        with self._lock:
            item.result = result
            self._save()

    def _write_reply(self, item: Item) -> None:
        """Write the reply that fits the answer and the locks that are still closed."""
        result, locks = item.result, item.open_locks()
        if item.answer == "info" and result.reply and not item.verifications and not item.corrected_label:
            reply = result.reply  # already written by the AI in an earlier run
        else:
            decision = result.decision.model_copy(update={"label": item.label, "locked_actions": locks})
            try:
                reply = draft_reply(item.email, decision, result.terms, [v.action for v in item.verifications],
                                    item.answer, item.request, item.contact)
            except AIUnavailable:
                reply = fixed_reply(item.email, result.terms, item.answer, item.request, item.contact)
        with self._lock:
            if item.answer:  # it may have been taken back while the AI was writing
                item.reply = reply
            self._save()

    def _save(self) -> None:
        self._store.parent.mkdir(parents=True, exist_ok=True)
        rows = [item.model_dump() for item in self._items.values()]
        temporary = self._store.with_suffix(".tmp")
        temporary.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        temporary.replace(self._store)
