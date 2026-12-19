"""Check that a quote really is in the email, so invented evidence cannot decide anything."""
import re
import unicodedata

ZERO_WIDTH = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff\u00ad]")
_PUNCTUATION = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
                              "\u2013": "-", "\u2014": "-", "\u2026": "..."})


def normalize(text: str) -> str:
    """Forgive spacing, case and typographic quotes. Never forgive a changed word or digit."""
    text = ZERO_WIDTH.sub("", unicodedata.normalize("NFKC", text)).translate(_PUNCTUATION)
    return re.sub(r"\s+", " ", text).strip().casefold()


def is_quoted(quote: str, source: str) -> bool:
    quote = normalize(quote).strip("\"' ")
    return len(quote) >= 2 and quote in normalize(source)
