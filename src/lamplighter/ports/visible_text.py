"""Shows every character a reader could not see, as its code point, in a text."""

import re
import unicodedata

# Unicode categories that never show as what they are: controls, format
# characters such as the marks that turn text right to left, code points
# with no character yet, private use, and the line and paragraph
# separators. A lone surrogate, which is how a byte of a path that is not
# UTF-8 is read, cannot even be written out.
_UNSEEN_CATEGORIES = frozenset({"Cc", "Cf", "Cn", "Co", "Cs", "Zl", "Zp"})
# Letters and marks Unicode lets a reader leave unseen, whose category is
# not one of those: a combining joiner, the Hangul fillers, two Khmer
# vowels, the Mongolian and other variation selectors, and plane 14 with
# its tag characters. The fillers show as blank and Python takes them as
# names, which is why the category alone is not enough. From
# DerivedCoreProperties' Default_Ignorable_Code_Point.
_IGNORABLE = (
    (0x034F, 0x034F),
    (0x115F, 0x1160),
    (0x17B4, 0x17B5),
    (0x180B, 0x180F),
    (0x3164, 0x3164),
    (0xFE00, 0xFE0F),
    (0xFFA0, 0xFFA0),
    (0xE0000, 0xE0FFF),
)
_KEPT = frozenset({"\t", "\n", " "})
# The start of a shown code point that a cut left without its end.
_PART_SHOWN = re.compile(r"⟨(U(\+[0-9A-F]{0,6})?)?\Z")


def visible_text(text: str) -> str:
    """Give the text with each character a reader could not see as `⟨U+XXXX⟩`.

    A tab, a newline and the plain space stay as they are, and so does
    every other character that shows as itself. A hidden character is not
    taken out: in a change someone else wrote, it is itself a finding.
    """
    return "".join(_shown(character) for character in text)


def visible_within(text: str, most_bytes: int, note: str) -> str:
    """Give `visible_text(text)`, cut to at most `most_bytes` UTF-8 bytes with `note`.

    Each hidden character grows to several, so a shown text can outgrow a
    record or a blob its own text fits in. Past `most_bytes` it is cut
    before the last character that would not fit whole, a shown code point
    counting as one, and `note` ends it. `most_bytes` is at least the
    size of `note`.
    """
    shown = visible_text(text)
    if len(shown.encode("utf-8")) <= most_bytes:
        return shown
    room = most_bytes - len(note.encode("utf-8"))
    kept = shown.encode("utf-8")[:room].decode("utf-8", errors="ignore")
    # A cut inside a shown code point drops what is left of it.
    return _PART_SHOWN.sub("", kept) + note


def _shown(character: str) -> str:
    if character in _KEPT or not _unseen(character):
        return character
    return f"⟨U+{ord(character):04X}⟩"


def _unseen(character: str) -> bool:
    category = unicodedata.category(character)
    # Every space but the plain one looks like one and is another character.
    if category in _UNSEEN_CATEGORIES or category == "Zs":
        return True
    code = ord(character)
    return any(low <= code <= high for low, high in _IGNORABLE)
