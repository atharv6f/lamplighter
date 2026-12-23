"""Text as the owner link sends it: its writer, and where its unseen characters are.

The contract's rule for an unseen character is wider than the settings'
rule for a hidden one: it also names white space other than the plain
space, such as a tab, a line break or a no-break space, so a client can
show every character a reader could miss.
"""

import functools
import unicodedata
from dataclasses import replace

from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import TEXT_CHARS

# The categories the rule names: controls, format characters, surrogates,
# private use and unassigned code points.
_UNSEEN_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Co", "Cn"})

# Unicode's default-ignorable code points (the property
# Default_Ignorable_Code_Point of DerivedCoreProperties.txt, Unicode 16.0),
# as ranges with both ends in. Python's `unicodedata` does not give this
# property, so it is listed here. Most of these are format characters
# already; the rest are fillers and variation selectors that show nothing.
_DEFAULT_IGNORABLE = (
    (0x00AD, 0x00AD),
    (0x034F, 0x034F),
    (0x061C, 0x061C),
    (0x115F, 0x1160),
    (0x17B4, 0x17B5),
    (0x180B, 0x180F),
    (0x200B, 0x200F),
    (0x202A, 0x202E),
    (0x2060, 0x206F),
    (0x3164, 0x3164),
    (0xFE00, 0xFE0F),
    (0xFEFF, 0xFEFF),
    (0xFFA0, 0xFFA0),
    (0xFFF0, 0xFFF8),
    (0x1BCA0, 0x1BCA3),
    (0x1D173, 0x1D17A),
    (0xE0000, 0xE0FFF),
)


def marked(text: str, source: records.TextSource) -> records.MarkedText:
    """Give the text with its writer and each character a reader cannot see.

    Each unseen character is a run of its own, named by Unicode, so every
    client spells it out the same way.
    """
    unseen = _unseen_in(text, 0)
    return records.MarkedText(text=text, source=source, unseen=unseen, cut=False)


def marked_up_to_limit(
    text: str, source: records.TextSource, whole: records.BlobRef | None
) -> records.MarkedText:
    """Give the text marked, cut to the longest text sent whole when it is longer.

    `whole` names the blob that holds all of a cut text, when one was kept.
    """
    if len(text) <= TEXT_CHARS:
        return marked(text, source)
    start = marked(text[:TEXT_CHARS], source)
    return replace(start, cut=True, whole=whole)


def marked_longer(start: records.MarkedText, text: str) -> records.MarkedText:
    """Give `text` marked and cut as `marked_up_to_limit` gives it, with no blob.

    `start` is that same marking of an earlier, shorter text, such as what
    a model had written a moment ago. When `text` begins with it, only the
    part added is looked through, so marking a text that grows piece by
    piece costs about as much as marking it once.
    """
    if not text.startswith(start.text):
        return marked_up_to_limit(text, start.source, None)
    # A start already cut gains nothing: what is sent stops at the limit.
    place = len(start.text)
    added = text[place:TEXT_CHARS]
    return replace(
        start,
        text=start.text + added,
        unseen=start.unseen + _unseen_in(added, place),
        cut=len(text) > TEXT_CHARS,
    )


def _unseen_in(text: str, offset: int) -> tuple[records.Unseen, ...]:
    # The unseen characters of `text`, placed as if it began at `offset`.
    return tuple(
        records.Unseen(start=offset + at, end=offset + at + 1, name=_name(character))
        for at, character in enumerate(text)
        if _is_unseen(character)
    )


# Every character of every text a fold marks is looked at, and the rule
# takes about a microsecond for each, which made the first reading of a
# store's sessions slow. Text repeats a few hundred characters, so each
# is judged once. The bound keeps a text of many rare characters from
# growing the cache without end.
@functools.lru_cache(maxsize=65_536)
def _is_unseen(character: str) -> bool:
    """Say whether the contract's rule names this character as unseen."""
    if character.isspace():
        return character != " "
    if unicodedata.category(character) in _UNSEEN_CATEGORIES:
        return True
    point = ord(character)
    return any(low <= point <= high for low, high in _DEFAULT_IGNORABLE)


def _name(character: str) -> str:
    # A control character, a surrogate or an unassigned one has no Unicode
    # name, so its code point names it.
    return unicodedata.name(character, f"U+{ord(character):04X}")
