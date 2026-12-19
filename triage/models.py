"""Data that moves through the pipeline: email in, extraction from Claude, result out."""
from typing import Literal

from pydantic import BaseModel, Field

Label = Literal["deal", "spam", "scam"]


class Creator(BaseModel):
    name: str = ""
    platform: str = ""
    niche: str = ""
    followers: int | None = None


class FileReport(BaseModel):
    """What was found inside an attachment. `unread` says why nothing could be checked."""

    name: str
    text: str = ""
    links: list[str] = Field(default_factory=list)
    dangers: list[str] = Field(default_factory=list)
    unread: str | None = None


class Link(BaseModel):
    """What the reader sees and where it really goes."""

    text: str
    url: str


class Email(BaseModel):
    id: str
    creator: Creator = Field(default_factory=Creator)
    from_name: str = ""
    from_email: str
    reply_to: str | None = None
    subject: str = ""
    attachments: list[str] = Field(default_factory=list)
    files: list[FileReport] = Field(default_factory=list)
    earlier: str = ""
    body: str
    # Only known when the original .eml file was given.
    links: list[Link] = Field(default_factory=list)
    hidden_text: str = ""
    failed_checks: list[str] = Field(default_factory=list)

    def full_text(self) -> str:
        """Everything a quote may legitimately come from."""
        parts = [self.from_name, self.from_email, self.reply_to or "", self.subject,
                 *self.attachments, self.earlier, self.body, self.hidden_text]
        parts += [value for link in self.links for value in (link.text, link.url)]
        parts += [f"{name} failed" for name in self.failed_checks]
        for file in self.files:
            parts += [file.name, file.text, *file.links]
        return "\n".join(p for p in parts if p)


class Finding(BaseModel):
    """One signal, with the words in the email that show it."""

    code: str
    quote: str
    status: Literal["present", "unclear"] = "present"
    source: Literal["claude", "code"] = "claude"


class DealTerms(BaseModel):
    brand: str | None = None
    compensation: str | None = None
    deliverables: list[str] = Field(default_factory=list)
    deadline: str | None = None
    usage_rights: str | None = None
    exclusivity: str | None = None
    payment_terms: str | None = None

    def missing(self) -> list[str]:
        return [name for name in type(self).model_fields if name != "brand" and not getattr(self, name)]

    def has_concrete_term(self) -> bool:
        return bool(self.compensation or self.deliverables or self.deadline)


class Facts(BaseModel):
    """What the email is, separate from how risky it looks."""

    purpose: Literal["collaboration", "selling_to_creator", "promotion", "other"]
    sender_identified: bool
    written_for_creator: bool
    active_collaboration: bool
    we_replied_before: bool


class Decision(BaseModel):
    label: Label
    rule: str
    needs_review: bool
    review_reasons: list[str] = Field(default_factory=list)
    locked_actions: list[str] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
