"""Email in, decision and draft out.

Claude finds evidence -> code proves it -> code decides -> Claude drafts -> a person approves.
"""
import time

from pydantic import BaseModel

from . import ai, checks
from .ai import AIUnavailable
from .evidence import is_quoted
from .extract import Extraction, ReportedSignal, extract
from .models import DealTerms, Decision, Email, Finding
from .reply import Reply, draft_reply, fixed_reply
from .rules import decide
from .signals import SIGNALS, Kind


class Result(BaseModel):
    id: str
    status: str = "ok"
    error: str | None = None
    decision: Decision | None = None
    terms: DealTerms = DealTerms()
    dropped_terms: list[str] = []
    reply: Reply | None = None
    seconds: float = 0
    read_by: str = "Claude"
    saved: bool = False  # read in an earlier run, not just now


def _code_for(signal: ReportedSignal, email: Email, we_replied: bool) -> str:
    """Some requests are a scam from a stranger but only need a check in the right context."""
    if signal.code == "account_access":
        return "account_connect" if signal.host and checks.is_trusted(signal.host) else "suspicious_login"
    if signal.code == "pay_to_get_deal" and checks.is_trusted(email.from_email):
        return "buy_first_platform"
    if signal.code == "early_bank_or_id" and email.earlier and we_replied:
        return "details_in_conversation"  # a real conversation: lock it and ask, do not discard it
    return signal.code


def _prove_terms(found: Extraction, source: str) -> tuple[DealTerms, list[str]]:
    """Keep only values that are written in the email."""
    raw = found.terms.model_dump(exclude={"usd_per_deliverable", "deliverables"})
    kept = {k: v for k, v in raw.items() if v and is_quoted(v, source)}
    items = [d for d in found.terms.deliverables if is_quoted(d, source)]
    dropped = [k for k, v in raw.items() if v and k not in kept]
    dropped += ["deliverables"] if len(items) < len(found.terms.deliverables) else []
    return DealTerms(**kept, deliverables=items), dropped


def judge(email: Email, found: Extraction) -> tuple[Decision, DealTerms, list[str]]:
    """Everything between the two Claude calls. Pure code, so it can be tested without the API."""
    source = email.full_text()
    terms, dropped = _prove_terms(found, source)

    if email.continues_deal:  # we already said yes to this sender, so it is not a cold email
        found.facts.purpose = "collaboration"
        found.facts.active_collaboration = found.facts.sender_identified = found.facts.we_replied_before = True
    elif any(message.ours for message in email.history):
        found.facts.we_replied_before = True

    proven, unproven = [], []
    for signal in found.signals:
        finding = Finding(code=_code_for(signal, email, found.facts.we_replied_before), quote=signal.quote, status=signal.status)
        (proven if is_quoted(signal.quote, source) else unproven).append(finding)

    official = found.sender.official_domain
    if official and not is_quoted(checks.site(official), source):
        official = None
    mismatch = checks.check_sender(email, found.sender.role == "brand_staff", official)
    for_company = found.sender.role != "other" or (found.facts.purpose == "collaboration" and bool(terms.brand))
    proven += mismatch or checks.check_free_address(email, for_company, found.sender.admits_no_website)
    proven += checks.check_mentioned_domains(email)
    proven += checks.check_headers(email)
    proven += checks.check_links(email)
    proven += checks.check_files(email)
    proven += checks.check_file_login(email)
    proven += checks.check_pay(email.creator, found.terms.usd_per_deliverable, terms.compensation)

    if found.facts.purpose == "collaboration" and not found.facts.sender_identified:
        proven.append(Finding(code="unclear_sender", quote=email.from_email, source="code"))

    best: dict[str, Finding] = {}
    for finding in sorted(proven, key=lambda f: f.status != "present"):  # "present" beats "unclear"
        best.setdefault(finding.code, finding)
    decision = decide(list(best.values()), unproven, found.facts, terms)
    notes = [f"Not found in the email, so left blank: {d}" for d in dropped]
    if checks.has_hidden_text(email):
        notes.append("The email contains text that readers cannot see")
    if notes:
        decision.needs_review = True
        decision.review_reasons += notes
    return decision, terms, dropped


def process(email: Email, with_reply: bool = True) -> Result:
    start = time.perf_counter()
    result = Result(id=email.id, read_by=ai.name())
    try:
        result.decision, result.terms, result.dropped_terms = judge(email, extract(email))
    except AIUnavailable as error:
        result.status, result.error = "unprocessed", str(error)
    if with_reply and result.decision:
        try:
            result.reply = draft_reply(email, result.decision, result.terms)
        except AIUnavailable as error:
            result.error = f"No draft: {error}"
            result.reply = fixed_reply(email, result.terms) if result.decision.label == "deal" else None
    result.seconds = round(time.perf_counter() - start, 1)
    return result


def recheck_files(email: Email, before: Result) -> Result:
    """A file was added but no AI is available: keep the earlier reading and add what code can see."""
    found = checks.check_files(email) + checks.check_file_login(email)
    result = before.model_copy(deep=True)
    decision = result.decision
    known = {f.code for f in decision.findings}
    decision.findings += [f for f in found if f.code not in known]
    if any(SIGNALS[f.code].kind is Kind.STRONG for f in found):
        decision.label, decision.rule = "scam", "1: strong signal"
        result.reply = None
    else:
        decision.needs_review = True
        decision.review_reasons.append("No AI has read the file. Only the automatic file checks were done")
    return result
