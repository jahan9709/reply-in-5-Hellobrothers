"""Checks that need no AI: domains, attachments, links, hidden characters and pay size.

Nothing here opens a link or a file.
"""
import re

import tldextract

from .evidence import ZERO_WIDTH
from .models import Creator, Email, Finding
from .signals import FREE_MAIL, SHORTENERS, TRUSTED_PLATFORMS

_split = tldextract.TLDExtract(suffix_list_urls=())  # bundled list, no network call

RISKY_FILE = re.compile(
    r"\.(exe|scr|msi|bat|cmd|com|js|vbs|ps1|jar|lnk|dmg|pkg|iso|img|apk|hta)$", re.I)
ARCHIVE = re.compile(r"\.(zip|rar|7z|tar|gz)$", re.I)
PASSWORD_GIVEN = re.compile(r"\b(password|passcode|pw)\b\s*(is|:|=|-)", re.I)
NUMERIC_LINK = re.compile(r"https?://(?:\d{1,3}\.){3}\d{1,3}\b\S*", re.I)
HOST = re.compile(r"(?:https?://|www\.|@|\b)((?:[a-z0-9-]+\.)+[a-z]{2,})\b", re.I)

MAX_PER_1000_FOLLOWERS = 200
MIN_UNUSUAL_PAY = 2500


def site(address: str) -> str:
    """The part of a host that someone has to register: skims.partner.app -> partner.app."""
    host = re.sub(r"^https?://", "", address.strip().lower()).split("/")[0].split("@")[-1]
    parts = _split(host)
    return f"{parts.domain}.{parts.suffix}" if parts.suffix else ".".join(host.split(".")[-2:])


def is_trusted(address: str) -> bool:
    return site(address) in TRUSTED_PLATFORMS


def _edits(a: str, b: str) -> int:
    row = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, cb in enumerate(b, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (ca != cb))
    return row[-1]


def imitates(domain: str, official: str) -> bool:
    """One or two characters away from the real name, including an added hyphen."""
    a, b = domain.split(".")[0], official.split(".")[0]
    if a == b:
        return False
    return a.replace("-", "") == b.replace("-", "") or (len(b) >= 5 and _edits(a, b) <= (1 if len(b) < 9 else 2))


def check_sender(email: Email, claims_staff: bool, official_domain: str | None) -> list[Finding]:
    """Compare the sender with the official domain the email itself mentions."""
    if not official_domain:
        return []
    sender, official = site(email.from_email), site(official_domain)
    if sender == official or sender in TRUSTED_PLATFORMS:
        return []
    if imitates(sender, official):
        return [Finding(code="typo_domain", quote=email.from_email, source="code")]
    if claims_staff:
        return [Finding(code="sender_mismatch", quote=email.from_email, source="code")]
    return []


def check_mentioned_domains(email: Email) -> list[Finding]:
    """An email that mixes two nearly identical domains, such as pure-plate and pure-plat."""
    sender = site(email.from_email)
    twins = sorted(h for h in hosts(f"{email.earlier}\n{email.body}") if imitates(h, sender))
    return [Finding(code="typo_domain", quote=twins[0], source="code")] if twins else []


def check_headers(email: Email) -> list[Finding]:
    found = []
    if email.reply_to and site(email.reply_to) != site(email.from_email):
        found.append(Finding(code="reply_to_mismatch", quote=email.reply_to, source="code"))
    if email.failed_checks:
        found.append(Finding(code="failed_authentication", quote=f"{email.failed_checks[-1]} failed", source="code"))
    return found


def check_links(email: Email) -> list[Finding]:
    found = []
    for link in email.links:
        shown = HOST.search(link.text)
        if shown and site(shown[1]) != site(link.url):
            found.append(Finding(code="link_mismatch", quote=link.url, source="code"))
            break
    text = "\n".join([email.body, *(link.url for link in email.links), *(u for f in email.files for u in f.links)])
    numeric = NUMERIC_LINK.search(text)
    short = next((h for h in HOST.findall(text) if h.lower() in SHORTENERS), None)
    if numeric or short:
        found.append(Finding(code="masked_link", quote=numeric[0] if numeric else short, source="code"))
    return found


def check_free_address(email: Email, for_company: bool, admits_no_website: bool) -> list[Finding]:
    """A company on a personal address needs a check, unless it openly says it has no website yet."""
    if for_company and not admits_no_website and site(email.from_email) in FREE_MAIL:
        return [Finding(code="free_address", quote=email.from_email, source="code")]
    return []


LOGIN_REQUEST = re.compile(
    r"(?:sign|log)[ -]?in (?:with|using|to) your (?:google|gmail|youtube|instagram|tiktok|facebook|meta|apple|microsoft)\b[^.\n]*", re.I)


def check_file_login(email: Email) -> list[Finding]:
    """A file that asks for an account sign-in and links to a site nobody has approved."""
    for file in email.files:
        match = LOGIN_REQUEST.search(file.text)
        if match and any(not is_trusted(host) for link in file.links for host in hosts(link)):
            return [Finding(code="suspicious_login", quote=match[0].strip(), source="code")]
    return []


def check_files(email: Email) -> list[Finding]:
    text = "\n".join([email.earlier, email.body, *(file.text for file in email.files)])
    found = [name for name in email.attachments if RISKY_FILE.search(name)]
    if PASSWORD_GIVEN.search(text):
        found += [name for name in email.attachments if ARCHIVE.search(name)]
    found += [file.name for file in email.files if file.dangers]
    return [Finding(code="dangerous_file", quote=name, source="code") for name in dict.fromkeys(found)]


def check_pay(creator: Creator, usd_per_deliverable: float | None, quote: str | None) -> list[Finding]:
    """High for the creator's size AND high in absolute terms, so small creators are not flagged."""
    if not (creator.followers and usd_per_deliverable and quote):
        return []
    per_thousand = usd_per_deliverable / (creator.followers / 1000)
    if per_thousand > MAX_PER_1000_FOLLOWERS and usd_per_deliverable > MIN_UNUSUAL_PAY:
        return [Finding(code="unusual_pay", quote=quote, source="code")]
    return []


def has_hidden_text(email: Email) -> bool:
    return bool(email.hidden_text or ZERO_WIDTH.search(email.full_text()))


def hosts(text: str) -> set[str]:
    return {site(h) for h in HOST.findall(text)}
