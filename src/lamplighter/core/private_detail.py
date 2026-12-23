"""Finds the private details in a text by their shape, such as an address. Pure.

A shape is all this file knows. It cannot tell that a sentence is about
someone's health, or that a word is someone's first name.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from lamplighter.core.secret_shapes import card_numbers, tokens

type DetailKind = Literal["email", "phone", "street", "card", "key"]

# How a sentence names each kind.
KIND_WORDS: dict[DetailKind, str] = {
    "email": "the email address",
    "phone": "the phone number",
    "street": "the street address",
    "card": "a card number",
    "key": "a key or a token",
}
# These are never put in a sentence, and no yes sends one to a search.
_NEVER_SENT: tuple[DetailKind, ...] = ("card", "key")

# Tried only where a word starts: a long run with no `@` is then read once.
_EMAIL = re.compile(
    r"(?<![\w.%+'-])[A-Za-z0-9._%+'-]+@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,24}(?![A-Za-z0-9-])"
)
# `git@github.com:owner/repo` is how git writes an address of a repository.
_NOT_A_PERSON = "git@"
# With a country's code, in any grouping, or grouped as in North America. A
# bare run of digits is most often an id, a time or a size.
_PHONE = re.compile(
    r"(?<![\w+])\+\d[\d ().-]{7,20}\d(?!\w)"
    r"|(?<![\w.-])(?:1[ .-])?\(?[2-9]\d{2}\)?[ .-]{1,2}[2-9]\d{2}[ .-]\d{4}(?![\w-])"
)
_FEWEST_PHONE_DIGITS, _MOST_PHONE_DIGITS = 10, 15
# Numbers are compared by their last digits, since a country's code or a
# leading zero may be written or left out.
_COMPARED_DIGITS = 9
_STREET = re.compile(
    r"\b\d{1,5}[A-Za-z]?,? (?:[A-Z][\w'.-]* ){1,4}"
    r"(?:Street|St|Avenue|Ave|Road|Rd|Lane|Ln|Drive|Dr|Boulevard|Blvd|Court|Ct"
    r"|Place|Pl|Way|Terrace|Close|Crescent|Parkway|Pkwy|Highway|Hwy|Square|Sq)\b"
)


@dataclass(frozen=True, slots=True)
class PrivateDetail:
    """One detail of a text: what kind it is, and its words as the text has them."""

    kind: DetailKind
    text: str

    @property
    def may_be_sent(self) -> bool:
        """Say whether your yes can send it."""
        return self.kind not in _NEVER_SENT

    def in_words(self) -> str:
        """Name the detail in a sentence. A card or a key is never repeated."""
        words = KIND_WORDS[self.kind]
        return f"{words} {self.text}" if self.may_be_sent else words

    def is_in(self, text: str) -> bool:
        """Say whether `text` holds the detail, however it is spaced or grouped."""
        if self.kind in ("phone", "card"):
            return _digits(self.text)[-_COMPARED_DIGITS:] in _digits(text)
        if self.kind == "key":
            return self.text in text
        return f" {_words(self.text)} " in f" {_words(text)} "


def details_in(text: str) -> tuple[PrivateDetail, ...]:
    """Give each detail whose shape the text holds, in the order of the kinds."""
    found = [
        *(PrivateDetail("email", each) for each in _emails(text)),
        *(PrivateDetail("phone", each) for each in _phones(text)),
        *(PrivateDetail("street", each) for each in _STREET.findall(text)),
        *(PrivateDetail("card", each) for each in card_numbers(text)),
        *(PrivateDetail("key", each) for each in tokens(text)),
    ]
    return tuple(dict.fromkeys(found))


def unshared_details(
    sent: str, shared: Sequence[str], private: Sequence[str]
) -> tuple[PrivateDetail, ...]:
    """Give the details of `sent` that none of the `shared` texts holds.

    `shared` are the texts whose words may go out, such as your own
    messages, and `private` the others the model has read. A detail of a
    private text counts when `sent` holds it in another form, such as a
    phone number with its spaces taken out. A street address counts only
    when a private text holds it, since "512 GB Solid State Drive" has the
    shape of one.
    """
    own = [each for each in details_in(sent) if each.kind != "street"]
    known = [each for text in private for each in details_in(text) if each.is_in(sent)]
    found: list[PrivateDetail] = []
    for detail in (*own, *known):
        again = any(other.is_in(detail.text) for other in found)
        if not again and not any(detail.is_in(text) for text in shared):
            found.append(detail)
    return tuple(found)


def _emails(text: str) -> list[str]:
    found = _EMAIL.findall(text)
    return [each for each in found if not each.startswith(_NOT_A_PERSON)]


def _phones(text: str) -> list[str]:
    return [
        found
        for found in _PHONE.findall(text)
        if _FEWEST_PHONE_DIGITS <= len(_digits(found)) <= _MOST_PHONE_DIGITS
    ]


def _digits(text: str) -> str:
    return "".join(char for char in text if char.isdigit())


def _words(text: str) -> str:
    # Small letters, with each run of anything else made one space.
    return " ".join(re.findall(r"\w+", text.casefold()))
