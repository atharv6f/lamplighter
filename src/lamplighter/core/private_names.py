"""Finds the words of a call that may be a full name only a private text holds. Pure.

`Grant Hollis` and `Hudson Yards` have the same shape, so a NameFinder
says which of the words found here are a person. A first name alone is
never looked for: too many of them are also words of any search.
"""

import re
from collections.abc import Iterator, Sequence

from lamplighter.core.private_detail import (
    PrivateDetail,
    parts_of_details,
    plain_words,
)

# A word that does not start with a small letter: `Hollis`, `O'Brien`. A full
# stop belongs to a short one, as in `M.` or `Dr.`, and else ends a sentence.
# The `'s` of `Hollis's` is no part of it.
_LETTERS = r"[^\W\d_]"
_LARGE = r"[^\W\d_a-zß-öø-ÿ]"
_SHORT = rf"{_LARGE}{_LETTERS}{{0,2}}\."
_LONG = rf"{_LARGE}{_LETTERS}*(?:(?!['’]s\b)['’-]{_LETTERS}+)*"
_CAPITAL = rf"(?:{_SHORT}|{_LONG})"
# The small words that stand inside a name, as in `Maria de la Cruz`.
_SMALL = r"(?:al|bin|da|de|del|den|der|di|dos|du|el|la|le|van|von|y)"
_CAPITALS = re.compile(rf"(?<!\w){_CAPITAL}(?: +(?:{_SMALL} +){{0,2}}{_CAPITAL})+")


def may_be_names(
    sent: str, shared: Sequence[str], private: Sequence[str]
) -> tuple[str, ...]:
    """Give each run of capitalised words that `sent` and a `private` text both hold.

    `sent` may write it in any way, such as `grant-hollis`. A run that a
    `shared` text holds may go out, so it is left out. The words of an
    email address such as `grant.hollis@example.com` count as such a run.
    """
    runs = dict.fromkeys(run for text in private for run in _runs(text))
    words = f" {plain_words(sent)} "
    parts = dict.fromkeys(_part_in(words, run) for run in runs)
    return tuple(
        part
        for part in parts
        if part is not None
        and not any(PrivateDetail("name", part).is_in(text) for text in shared)
    )


def _runs(text: str) -> Iterator[str]:
    for run in _CAPITALS.findall(text):
        # A finder knows no name in capitals alone, as a form may write it.
        written = run.title() if run.isupper() else run
        yield written.removesuffix(".")
    for part in parts_of_details(text):
        if part.kind == "email_name":
            yield " ".join(re.split(r"[._-]", part.text)).title()


def _part_in(words: str, run: str) -> str | None:
    # The longest part of the run that is sent, of two words or more.
    run_words = run.split()
    for size in range(len(run_words), 1, -1):
        for start in range(len(run_words) - size + 1):
            part = " ".join(run_words[start : start + size])
            if f" {plain_words(part)} " in words:
                return part
    return None
