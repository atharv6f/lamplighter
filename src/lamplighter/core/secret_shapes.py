"""The shape rules that refuse a memory that looks like a secret. Pure.

These are the rules that need no secret's value. The rule for a secret in
use is the scan's, and app code joins the two, so core never holds a
secret. A false refusal costs one fact, which can be said again in other
words; a missed secret would sit in every later prompt. So the rules lean
to refusing.
"""

import math
import re
from collections import Counter

_PRIVATE_KEY = ("-----BEGIN", "PRIVATE KEY")
_PREFIXES = tuple(
    re.compile(pattern)
    for pattern in (
        r"sk-ant-[A-Za-z0-9_-]{20,}",
        r"gh[pousr]_[A-Za-z0-9]{30,}",
        r"(?:AKIA|ASIA)[A-Z2-7]{16}",
        r"xox[abprs]-[A-Za-z0-9-]{10,}",
        r"(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}",
        r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}",
    )
)
# A keyword, then within three characters `=`, `:` or the word `is`, then a
# run of four or more characters that are not white space. Read on the
# case-folded text.
_KEYWORD_VALUE = re.compile(
    r"\b(?:password|passwd|pwd|passcode|secret|token|api key|apikey|api_key|pin)\b"
    r".{0,3}?(?:=|:|\bis\b)\s*\S{4,}"
)
_RUN = re.compile(r"[A-Za-z0-9+/=_-]{23,}")
_MOST_RANDOM_BITS = 4.5
# A run of digit groups, each joined to the next by one space or hyphen.
_DIGITS = re.compile(r"\d+(?:[ -]\d+)*")
_SEPARATORS = re.compile(r"[ -]")


def secret_shape(text: str) -> str | None:
    """Name the first shape rule the text breaks, in the order of the rules, or None.

    The rules are `private_key`, `token_prefix`, `keyword_value`,
    `random_token` and `card_number`.
    """
    if all(part in text for part in _PRIVATE_KEY):
        return "private_key"
    if any(prefix.search(text) for prefix in _PREFIXES):
        return "token_prefix"
    if _KEYWORD_VALUE.search(text.casefold()):
        return "keyword_value"
    if any(_entropy(run.group()) >= _MOST_RANDOM_BITS for run in _RUN.finditer(text)):
        return "random_token"
    if any(_holds_card(run.group()) for run in _DIGITS.finditer(text)):
        return "card_number"
    return None


def _entropy(run: str) -> float:
    """Give Shannon's entropy of the run's characters, in bits a character."""
    size = len(run)
    return -sum(
        count / size * math.log2(count / size) for count in Counter(run).values()
    )


def _holds_card(run: str) -> bool:
    """Say whether some groups in a row of the run make a card number.

    A card can sit beside other numbers, such as its expiry or its code,
    so each stretch of whole groups is tried, not only the whole run.
    """
    groups = _SEPARATORS.split(run)
    for first in range(len(groups)):
        for last in range(first + 1, len(groups) + 1):
            digits = "".join(groups[first:last])
            if len(digits) > 19:
                # Longer stretches from this group are longer still.
                break
            if len(digits) >= 13 and _luhn(digits):
                return True
    return False


def _luhn(digits: str) -> bool:
    total = 0
    for place, character in enumerate(reversed(digits)):
        digit = int(character)
        if place % 2 == 1:
            digit = digit * 2 - 9 if digit > 4 else digit * 2
        total += digit
    return total % 10 == 0
