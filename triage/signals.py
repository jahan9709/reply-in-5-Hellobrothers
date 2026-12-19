"""The signal catalogue: what we look for and how much each finding counts.

STRONG  one is enough to call an email a scam
MEDIUM  counted per group, so two hints about the same thing count once
HOLD    never changes the label, only locks a risky action until a human verifies
"""
from dataclasses import dataclass
from enum import Enum


class Kind(str, Enum):
    STRONG = "strong"
    MEDIUM = "medium"
    HOLD = "hold"


class Action(str, Enum):
    """Things a manager must not do until the sender is verified out of band."""

    SIGN_IN = "sign_in"
    OPEN_FILE = "open_file"
    PAY = "pay"
    SHARE_DETAILS = "share_bank_or_id"
    CHANGE_PAYOUT = "change_bank_details"
    VERIFY_SENDER = "trust_sender"
    IDENTIFY = "agree_terms"


@dataclass(frozen=True)
class Signal:
    kind: Kind
    title: str
    group: str = ""
    locks: Action | None = None


SIGNALS: dict[str, Signal] = {
    # Strong
    "pay_to_get_deal": Signal(Kind.STRONG, "Creator must pay to get the deal", locks=Action.PAY),
    "overpayment_refund": Signal(Kind.STRONG, "Asks to send part of a payment back", locks=Action.PAY),
    "credential_request": Signal(Kind.STRONG, "Asks for a password, code or channel access", locks=Action.SIGN_IN),
    "suspicious_login": Signal(Kind.STRONG, "Account sign-in on an untrusted site", locks=Action.SIGN_IN),
    "dangerous_file": Signal(Kind.STRONG, "Executable or password-protected file", locks=Action.OPEN_FILE),
    "remote_or_command": Signal(Kind.STRONG, "Asks for remote access or to run something", locks=Action.OPEN_FILE),
    "install_to_continue": Signal(
        Kind.STRONG, "Must install a program to see the brief or go on", locks=Action.OPEN_FILE),
    "early_bank_or_id": Signal(Kind.STRONG, "Bank or ID details before terms are agreed", locks=Action.SHARE_DETAILS),
    "ai_instruction": Signal(Kind.STRONG, "Text that tries to steer an AI assistant"),
    "fake_alert_or_bill": Signal(Kind.STRONG, "Unexpected bill, warning or official demand"),
    "unsafe_request": Signal(Kind.STRONG, "Asks for private photos or video"),
    # Medium
    "typo_domain": Signal(Kind.MEDIUM, "Two almost identical addresses", "identity", Action.VERIFY_SENDER),
    "sender_mismatch": Signal(Kind.MEDIUM, "Sender domain is not the official one", "identity", Action.VERIFY_SENDER),
    "failed_authentication": Signal(
        Kind.MEDIUM, "The sender address could not be confirmed", "identity", Action.VERIFY_SENDER),
    "link_mismatch": Signal(Kind.MEDIUM, "A link goes somewhere else than it says", "link", Action.SIGN_IN),
    "masked_link": Signal(Kind.MEDIUM, "A shortened or numeric link hides its destination", "link", Action.SIGN_IN),
    "unknown_platform": Signal(Kind.MEDIUM, "Sends the creator to an unknown platform", "link", Action.SIGN_IN),
    "software_download": Signal(Kind.MEDIUM, "Asks to install software outside a store", "link", Action.OPEN_FILE),
    "chat_only": Signal(Kind.MEDIUM, "Insists on leaving email for a chat app", "contact"),
    "avoids_calls": Signal(Kind.MEDIUM, "Refuses to talk by phone or video", "contact"),
    "unusual_pay": Signal(Kind.MEDIUM, "Pay is far above the creator's size", "money"),
    "crypto_pay": Signal(Kind.MEDIUM, "Pays in crypto or gift cards", "money"),
    "pressure": Signal(Kind.MEDIUM, "Threatens to cancel within hours", "behavior"),
    "address_change": Signal(
        Kind.MEDIUM, "Says it now uses a different address", "behavior", Action.VERIFY_SENDER),
    "evasive_terms": Signal(Kind.MEDIUM, "Avoids basic details", "behavior"),
    # Hold
    "account_connect": Signal(Kind.HOLD, "Trusted platform asks to connect an account", locks=Action.SIGN_IN),
    "payout_details": Signal(Kind.HOLD, "Asks for payout details after agreement", locks=Action.SHARE_DETAILS),
    "details_in_conversation": Signal(
        Kind.HOLD, "Asks for bank or ID details before a contract", locks=Action.SHARE_DETAILS),
    "unclear_sender": Signal(Kind.HOLD, "Does not clearly say which company it is from", locks=Action.IDENTIFY),
    "free_address": Signal(
        Kind.HOLD, "Says it is a company but writes from a personal address", locks=Action.VERIFY_SENDER),
    # Agencies and mailing services do this too, so it only asks for a check.
    "reply_to_mismatch": Signal(
        Kind.HOLD, "Replies go to a different company address", locks=Action.VERIFY_SENDER),
    "payment_change": Signal(Kind.HOLD, "Bank or payment details changed", locks=Action.CHANGE_PAYOUT),
    "buy_first_platform": Signal(Kind.HOLD, "Official buy-first reimbursement", locks=Action.PAY),
    "unread_content": Signal(Kind.HOLD, "Key details are only in a file, image or link", locks=Action.OPEN_FILE),
}

# Anyone can open an address here, so it says nothing about who is writing.
FREE_MAIL = frozenset({
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com", "icloud.com", "aol.com",
    "proton.me", "protonmail.com", "gmx.com", "mail.com", "mail.ru", "yandex.com", "qq.com", "163.com",
    "naver.com", "daum.net", "hanmail.net", "kakao.com", "nate.com", "mailbox.example", "freemail.example",
})

SHORTENERS = frozenset({
    "bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "buff.ly", "rebrand.ly", "cutt.ly", "shorturl.at",
    "t.ly", "rb.gy", "han.gl", "me2.do", "vo.la", "short.example",
})

# Exact registrable domains a human has approved. File hosts never belong here.
TRUSTED_PLATFORMS = frozenset({"creatorhub.example", "collabport.example"})
