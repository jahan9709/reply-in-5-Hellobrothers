"""The decision. Plain code, no AI: the same findings always give the same label."""
from .models import Decision, DealTerms, Facts, Finding
from .signals import SIGNALS, Kind


def decide(findings: list[Finding], unproven: list[Finding], facts: Facts, terms: DealTerms) -> Decision:
    """Apply the label rules in order and stop at the first match.

    `unproven` holds findings whose quote was not found in the email. They are never
    thrown away: losing a real scam signal would turn a scam into a deal.
    """
    present = [f for f in findings if f.status == "present"]
    strong = [f for f in present if SIGNALS[f.code].kind is Kind.STRONG]
    groups = {SIGNALS[f.code].group for f in present if SIGNALS[f.code].kind is Kind.MEDIUM}
    unproven_strong = [f for f in unproven if SIGNALS[f.code].kind is Kind.STRONG]

    reasons: list[str] = []
    if strong:
        label, rule = "scam", "1: strong signal"
    elif ("identity" in groups and len(groups) >= 2) or len(groups) >= 3:
        label, rule = "scam", "2: medium signals from different groups"
    elif unproven_strong:
        label, rule = "scam", "unproven strong signal"
        reasons.append("A scam signal was reported but its quote is not in the email")
    elif facts.purpose in ("selling_to_creator", "promotion"):
        label, rule = "spam", "3: selling or promotion"
    elif not (facts.written_for_creator or facts.active_collaboration or terms.has_concrete_term()):
        label, rule = "spam", "4: not written for this creator and no terms"
        if facts.purpose == "collaboration" and facts.sender_identified:
            reasons.append("May be a real offer, but it says very little")
    elif facts.purpose == "collaboration" and facts.sender_identified:
        label, rule = "deal", "5: collaboration from an identified sender"
    else:
        label, rule = "spam", "6: anything else"
        reasons.append("Does not fit any rule")

    if label != "scam":
        reasons += [SIGNALS[f.code].title for f in findings if SIGNALS[f.code].kind is not Kind.STRONG]
        reasons += [f"Unclear: {SIGNALS[f.code].title}" for f in findings
                    if f.status == "unclear" and SIGNALS[f.code].kind is Kind.STRONG]
        reasons += [f"Unproven: {SIGNALS[f.code].title}" for f in unproven]

    locks = {SIGNALS[f.code].locks for f in findings + unproven} - {None}
    return Decision(
        label=label,
        rule=rule,
        needs_review=bool(reasons),
        review_reasons=list(dict.fromkeys(reasons)),
        locked_actions=sorted(a.value for a in locks),
        findings=findings + unproven,
    )
