"""Read an original email file (.eml): headers, real link addresses, hidden text and attachments.

The text a person sees can differ from where a link goes, so both are kept.
"""
import re
from email import message_from_bytes, policy
from email.utils import parseaddr
from html.parser import HTMLParser

from .files import inspect
from .models import Creator, Email, Link

HIDDEN = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0(?![.\d])|opacity\s*:\s*0(?![.\d])", re.I)
BLOCKS = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "table"}
EMPTY = {"br", "img", "hr", "meta", "link", "input", "area", "base", "col", "wbr"}
MAX_ATTACHMENTS = 5


class _Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.shown, self.hidden, self.links = [], [], []
        self._stack: list[tuple[str, bool]] = []
        self._href: str | None = None
        self._label: list[str] = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag not in EMPTY:
            covered = bool(self._stack and self._stack[-1][1])
            hides = "hidden" in attrs or tag in ("script", "style", "title") or bool(HIDDEN.search(attrs.get("style") or ""))
            self._stack.append((tag, covered or hides))
        if tag in BLOCKS:
            self.shown.append("\n")
        if tag == "a" and attrs.get("href"):
            self._href, self._label = attrs["href"].strip(), []

    def handle_endtag(self, tag):
        if tag == "a" and self._href:
            self.links.append(Link(text=" ".join("".join(self._label).split()), url=self._href))
            self._href = None
        for at in range(len(self._stack) - 1, -1, -1):
            if self._stack[at][0] == tag:
                del self._stack[at:]
                break

    def handle_data(self, data):
        if self._stack and self._stack[-1][1]:
            if not any(tag in ("script", "style", "title") for tag, _ in self._stack):
                self.hidden.append(data)
            return
        self.shown.append(data)
        if self._href:
            self._label.append(data)


def _tidy(parts: list[str]) -> str:
    return re.sub(r"\n\s*\n\s*", "\n\n", re.sub(r"[ \t\r\f]+", " ", "".join(parts))).strip()


def failed_checks(header: str) -> list[str]:
    """SPF, DKIM and DMARC results the receiving server wrote down."""
    return [name.upper() for name, result in re.findall(r"\b(spf|dkim|dmarc)\s*=\s*(\w+)", header, re.I)
            if result.lower() in ("fail", "softfail", "permerror")]


def read_eml(id: str, data: bytes, creator: Creator) -> Email:
    message = message_from_bytes(data, policy=policy.default)
    from_name, from_email = parseaddr(str(message["From"] or ""))
    if "@" not in from_email:
        raise ValueError("This is not an original email file")

    html, plain = message.get_body(("html",)), message.get_body(("plain",))
    page = _Page()
    if html:
        page.feed(html.get_content())
    files = []
    for part in list(message.iter_attachments())[:MAX_ATTACHMENTS]:
        content = part.get_payload(decode=True)
        if part.get_filename() and content:
            files.append(inspect(part.get_filename(), content))
    return Email(
        id=id, creator=creator, from_name=from_name, from_email=from_email,
        reply_to=parseaddr(str(message["Reply-To"] or ""))[1] or None,
        subject=str(message["Subject"] or ""),
        body=_tidy(page.shown) if html else (plain.get_content().strip() if plain else ""),
        hidden_text=_tidy(page.hidden),
        links=[link for link in page.links if link.url.lower().startswith(("http://", "https://"))],
        # Only the first header: ours is added on top, and a sender can write fake ones below it.
        failed_checks=failed_checks(str(message.get("Authentication-Results") or "")),
        attachments=[f.name for f in files], files=files,
    )
