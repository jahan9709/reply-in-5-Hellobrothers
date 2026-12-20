"""The manager screen. Run: uvicorn triage.server:app

There is deliberately no endpoint that sends email, opens a link or opens a file.
"""
import base64
import binascii
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .eml import read_eml
from .feed import ANSWERED_BEFORE, Feed, PracticeEmails
from .gmail import PREFIX, GmailEmails, GmailProblem
from .inbox import Inbox, Refused, Saved, load_conversations, load_saved
from .models import Creator, Email, Label
from .reply import Answer
from .signals import SIGNALS

ROOT = Path(__file__).resolve().parent.parent
app = FastAPI(title="Reply in 5")
STORE = ROOT / "out" / "inbox.json"
conversations = {item.email.id: item for item in load_conversations(ROOT / "data" / "conversations.jsonl")}
answered_before = [conversations[id] for id in ANSWERED_BEFORE]
# A new email arrives without its history: the inbox finds that itself, like for any other email.
arriving = {id: Saved(email=item.email.model_copy(update={"history": [], "earlier": "", "continues_deal": False}), result=item.result)
            for id, item in conversations.items() if id not in ANSWERED_BEFORE}
saved = load_saved(ROOT / "data" / "saved_results.jsonl") | arriving
first_run = not STORE.exists()
inbox = Inbox(store=STORE, saved=saved)
if first_run:
    inbox.put(answered_before)
practice = PracticeEmails(inbox, [row.email for row in saved.values()])
feed = Feed(inbox, practice, seconds=(3, 6))
gmail = GmailEmails(inbox, ROOT / "out", Creator(name="Mia Torres", platform="YouTube", niche="home cooking", followers=84_000))
gmail_feed = Feed(inbox, gmail, endless=True)


class NewEmail(BaseModel):
    creator: Creator
    from_name: str = Field("", max_length=200)
    from_email: str = Field(min_length=3, max_length=320)
    subject: str = Field("", max_length=500)
    body: str = Field(min_length=1, max_length=20_000)
    earlier: str = Field("", max_length=20_000)


class OriginalEmail(BaseModel):
    creator: Creator
    data: str = Field(max_length=14_000_000)  # base64 of at most 10 MB
    earlier: str = Field("", max_length=20_000)


class FileRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    data: str = Field(max_length=7_000_000)  # base64 of at most 5 MB


class VerifyRequest(BaseModel):
    action: str
    person: str = Field(max_length=200)
    contact: str = Field(max_length=300)


class LabelRequest(BaseModel):
    label: Label


class AnswerRequest(BaseModel):
    answer: Answer | None
    request: str = Field("", max_length=100)
    contact: str = Field("", max_length=300)
    meeting_at: float | None = None


class RemindRequest(BaseModel):
    at: float | None


class FeedRequest(BaseModel):
    running: bool


class ApproveRequest(BaseModel):
    text: str = Field(max_length=20_000)
    checked: bool = False


@app.exception_handler(Refused)
def refused(_: Request, error: Refused):
    return JSONResponse({"detail": str(error)}, status_code=409)


@app.exception_handler(KeyError)
def missing(_: Request, __: KeyError):
    return JSONResponse({"detail": "No such email"}, status_code=404)


@app.middleware("http")
async def always_check_for_updates(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/api/inbox")
def get_inbox():
    signals = {code: {"title": s.title, "kind": s.kind.value} for code, s in SIGNALS.items()}
    return {"now": time.time(), "signals": signals, "items": inbox.view(), "arriving": feed.running,
            "gmail": {"available": gmail.available, "running": gmail_feed.running, "problem": gmail_feed.problem}}


@app.post("/api/emails")
def add_email(new: NewEmail):
    return inbox.add(Email(id=uuid.uuid4().hex[:8], **new.model_dump()))


def _bytes(text: str) -> bytes:
    try:
        return base64.b64decode(text, validate=True)
    except binascii.Error:
        raise Refused("The file did not arrive complete") from None


@app.post("/api/originals")
def add_original(new: OriginalEmail):
    try:
        email = read_eml(uuid.uuid4().hex[:8], _bytes(new.data), new.creator)
    except (ValueError, LookupError) as error:  # LookupError: unknown text encoding
        raise Refused(f"The email file could not be read: {error}") from None
    return inbox.add(email.model_copy(update={"earlier": new.earlier}) if new.earlier else email)


@app.post("/api/emails/{id}/files")
def check_file(id: str, request: FileRequest):
    return inbox.check_file(id, request.name, _bytes(request.data))


@app.post("/api/emails/{id}/verify")
def verify(id: str, request: VerifyRequest):
    return inbox.verify(id, request.action, request.person, request.contact)


@app.post("/api/emails/{id}/label")
def correct_label(id: str, request: LabelRequest):
    return inbox.correct(id, request.label)


@app.post("/api/emails/{id}/answer")
def answer(id: str, request: AnswerRequest):
    return inbox.answer(id, request.answer, request.request, request.contact, request.meeting_at)


@app.post("/api/emails/{id}/remind")
def remind(id: str, request: RemindRequest):
    return inbox.remind(id, request.at)


@app.post("/api/emails/{id}/approve")
def approve(id: str, request: ApproveRequest):
    return inbox.approve(id, request.text, request.checked)


@app.post("/api/restart")
def restart():
    feed.stop()
    gmail_feed.stop()
    senders = {item.email.from_email for item in conversations.values()}
    samples = {item["email"]["id"] for item in inbox.view()
               if item["email"]["id"].startswith(PREFIX) or item["email"]["from_email"] in senders}
    inbox.restart(remove=practice.ids | samples)
    inbox.put(answered_before)
    return inbox.view()


@app.post("/api/feed")
def switch_feed(request: FeedRequest):
    feed.start() if request.running else feed.stop()
    return {"arriving": feed.running}


@app.post("/api/gmail")
def switch_gmail(request: FeedRequest):
    """The first time, this waits while the manager signs in on Google's own page."""
    if not request.running:
        gmail_feed.stop()
    elif not gmail_feed.running:
        try:
            gmail.connect()
        except GmailProblem as problem:
            raise Refused(str(problem)) from None
        gmail_feed.start()
    return {"running": gmail_feed.running}


@app.get("/")
def page():
    return FileResponse(ROOT / "web" / "index.html")


app.mount("/web", StaticFiles(directory=ROOT / "web"), name="web")
