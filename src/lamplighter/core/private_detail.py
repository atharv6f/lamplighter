"""Finds the private details in a text by their shape, such as an address. Pure.

A shape is all this file knows. It cannot tell that a sentence is about
someone's health, or that two words are someone's name: `private_names.py`
asks for those.
"""

import re
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Literal

from lamplighter.core.secret_shapes import card_numbers, tokens

type DetailKind = Literal[
    "email", "email_name", "name", "phone", "street", "card", "key"
]

# How a sentence names each kind.
KIND_WORDS: dict[DetailKind, str] = {
    "email": "the email address",
    "email_name": "the name of an email address,",
    "name": "the name",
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
# `priya.raman` is one person's. `info` and `jobs` are words of any search.
_NAME = re.compile(r"[a-z0-9]+(?:[._-][a-z0-9]+)+", re.IGNORECASE)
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
# The two ways to write what ends a street's name, and a direction in it. Both
# are read as the long one, so `Willow Bend Rd` is `Willow Bend Road`.
_SHORT_FORMS = {
    "st": "street",
    "ave": "avenue",
    "rd": "road",
    "ln": "lane",
    "dr": "drive",
    "blvd": "boulevard",
    "ct": "court",
    "pl": "place",
    "ter": "terrace",
    "cir": "circle",
    "pkwy": "parkway",
    "hwy": "highway",
    "sq": "square",
    "n": "north",
    "s": "south",
    "e": "east",
    "w": "west",
}
_HOUSE = re.compile(r"\d+[a-z]? ")
_STREET = re.compile(
    r"\b(\d{1,5}[A-Za-z]?),? ((?:(?:[A-Z][\w'.-]*|\d+(?:st|nd|rd|th)) ){1,4}"
    r"(?:Street|St|Avenue|Ave|Road|Rd|Lane|Ln|Drive|Dr|Boulevard|Blvd|Court|Ct"
    r"|Place|Pl|Way|Terrace|Ter|Close|Crescent|Circle|Cir|Parkway|Pkwy|Highway|Hwy"
    r"|Square|Sq)\b)"
    # A town after it says that the words are an address, and not "3 Google
    # Drive folders" or "9 Supreme Court justices".
    r"(?=(\.?, [A-Z])?)"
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
            return _compared(self.text) in _digits(text)
        if self.kind == "key":
            return self.text in text
        if self.kind == "email_name":
            return self.text.casefold() in text.casefold()
        return f" {self.words()} " in f" {plain_words(text)} "

    def words(self) -> str:
        """Give the words that a text with the detail has in a row."""
        words = plain_words(self.text)
        if self.kind == "street" and _HOUSE.match(words):
            # The number and the name find the house, with no "Road" after them.
            return words.rpartition(" ")[0]
        return words


def details_in(text: str) -> tuple[PrivateDetail, ...]:
    """Give each detail whose shape the text holds, in the order of the kinds."""
    found = [
        *(PrivateDetail("email", each) for each in _emails(text)),
        *(PrivateDetail("phone", each) for each in _phones(text)),
        *(PrivateDetail("street", f"{no} {name}") for no, name, _ in _streets(text)),
        *(PrivateDetail("card", each) for each in card_numbers(text)),
        *(PrivateDetail("key", each) for each in tokens(text)),
    ]
    return tuple(dict.fromkeys(found))


def parts_of_details(text: str) -> tuple[PrivateDetail, ...]:
    """Give the parts of the text's details that point at someone on their own.

    That is the name of a street with a town after it, and the name before
    the `@` of an email address when it has a dot or the like in it. A
    model told to leave a detail out may send such a part in its place.
    """
    streets = [name for _, name, town in _streets(text) if town]
    names = [each.partition("@")[0] for each in _emails(text)]
    return (
        *(PrivateDetail("street", each) for each in streets),
        *(PrivateDetail("email_name", each) for each in names if _NAME.fullmatch(each)),
    )


def unshared_details(
    sent: str, shared: Sequence[str], private: Sequence[str]
) -> tuple[PrivateDetail, ...]:
    """Give the details of `sent` that none of the `shared` texts holds.

    `shared` are the texts whose words may go out, such as your own
    messages, and `private` the others the model has read. A detail of a
    private text counts when `sent` holds it in another form, such as a
    phone number with its spaces taken out, and so does a part of one. A
    street address counts only when a private text holds it, since "512 GB
    Solid State Drive" has the shape of one.
    """
    own = [each for each in details_in(sent) if each.kind != "street"]
    whole = [each for text in private for each in details_in(text)]
    parts = [each for text in private for each in parts_of_details(text)]
    known = [each for each in (*whole, *parts) if each.is_in(sent)]
    found: list[PrivateDetail] = []
    for detail in (*own, *known):
        # A part of a detail that was found says nothing more.
        again = any(
            other.is_in(detail.text) or detail.is_in(other.text) for other in found
        )
        if not again and not any(detail.is_in(text) for text in shared):
            found.append(detail)
    return tuple(found)


def carried_details(
    sent: str, shared: Sequence[str], private: Sequence[str]
) -> Iterator[PrivateDetail]:
    """Give the details that `sent` takes from a private text, and no shared one holds.

    `sent` may be a whole sheet, with thousands of details. So each text is gone
    through once for all of them, and who needs only the first few can stop there:
    a card or a key comes first, and one of each kind before a second of any.
    """
    own = [each for each in details_in(sent) if each.kind != "street"]
    whole = [each for text in private for each in details_in(text)]
    parts = [each for text in private for each in parts_of_details(text)]
    wanted = tuple(dict.fromkeys((*own, *whole, *parts)))
    from_private = set[PrivateDetail]().union(*(held_in(t, wanted) for t in private))
    taken = from_private & held_in(sent, wanted)
    in_sent = [each for each in wanted if each in taken]
    in_shared = set[PrivateDetail]().union(*(held_in(t, in_sent) for t in shared))
    given: list[PrivateDetail] = []
    for detail in _kinds_in_turn([each for each in in_sent if each not in in_shared]):
        # A part of a detail that was given says nothing more.
        again = any(
            other.is_in(detail.text) or detail.is_in(other.text) for other in given
        )
        if not again:
            given.append(detail)
            yield detail


def _kinds_in_turn(details: Sequence[PrivateDetail]) -> list[PrivateDetail]:
    seen: Counter[DetailKind] = Counter()
    places: list[tuple[int, bool]] = []
    for detail in details:
        places.append((seen[detail.kind], detail.may_be_sent))
        seen[detail.kind] += 1
    # The sort keeps the order of those with the same place.
    order = sorted(range(len(details)), key=places.__getitem__)
    return [details[at] for at in order]


def held_in(text: str, details: Sequence[PrivateDetail]) -> set[PrivateDetail]:
    """Give those of the details that `text` holds, as `is_in` says of each alone."""
    by_digits: dict[str, list[PrivateDetail]] = {}
    by_words: dict[int, dict[str, list[PrivateDetail]]] = {}
    held: set[PrivateDetail] = set()
    folded = text.casefold()
    for detail in details:
        if detail.kind in ("phone", "card"):
            by_digits.setdefault(_compared(detail.text), []).append(detail)
        elif detail.kind == "key":
            held.update([detail] if detail.text in text else [])
        elif detail.kind == "email_name":
            held.update([detail] if detail.text.casefold() in folded else [])
        else:
            words = detail.words()
            of_length = by_words.setdefault(words.count(" ") + 1, {})
            of_length.setdefault(words, []).append(detail)
    digits, words = _digits(text), plain_words(text).split()
    if by_digits:
        for at in range(len(digits) - _COMPARED_DIGITS + 1):
            held.update(by_digits.get(digits[at : at + _COMPARED_DIGITS], ()))
    for length, wanted in by_words.items():
        for at in range(len(words) - length + 1):
            held.update(wanted.get(" ".join(words[at : at + length]), ()))
    return held


def plain_words(text: str) -> str:
    """Give the text's words in one way of writing them, to compare two texts by."""
    # Small letters, each run of anything else made one space, and the short
    # forms of a street's words written out.
    words: list[str] = re.findall(r"[^\W_]+", text.casefold())
    return " ".join(_SHORT_FORMS.get(word, word) for word in words)


def _emails(text: str) -> list[str]:
    found = _EMAIL.findall(text)
    return [each for each in found if not each.startswith(_NOT_A_PERSON)]


def _streets(text: str) -> list[tuple[str, str, str]]:
    # The number, the street's name, and the start of a town after them.
    return _STREET.findall(text)


def _phones(text: str) -> list[str]:
    return [
        found
        for found in _PHONE.findall(text)
        if _FEWEST_PHONE_DIGITS <= len(_digits(found)) <= _MOST_PHONE_DIGITS
    ]


def _compared(number: str) -> str:
    return _digits(number)[-_COMPARED_DIGITS:]


def _digits(text: str) -> str:
    return "".join(char for char in text if char.isdigit())
