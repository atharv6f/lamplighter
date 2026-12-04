"""The normal form of a memory's text, and the rule against characters no one can see.

Pure. The normal form is for comparing texts and making ids, never for
changing what is saved.
"""

import unicodedata

# Default_Ignorable_Code_Point, from DerivedCoreProperties.txt of Unicode
# 18.0.0, dated 2026-08-07, as (first, last) pairs: tags, bidi controls and
# marks, zero-width characters, word joiners, invisible operators,
# variation selectors, the soft hyphen and the fillers. Python 3.13's
# unicodedata is Unicode 15.1.0, so a character assigned since then is
# `Cn` there and refused by the category rule too, which errs toward
# refusing.
IGNORABLE_RANGES: tuple[tuple[int, int], ...] = (
    (0x00AD, 0x00AD),
    (0x034F, 0x034F),
    (0x061C, 0x061C),
    (0x115F, 0x1160),
    (0x17B4, 0x17B5),
    (0x180B, 0x180D),
    (0x180E, 0x180E),
    (0x180F, 0x180F),
    (0x200B, 0x200F),
    (0x202A, 0x202E),
    (0x2060, 0x2064),
    (0x2065, 0x2065),
    (0x2066, 0x206F),
    (0x3164, 0x3164),
    (0xFE00, 0xFE0F),
    (0xFEFF, 0xFEFF),
    (0xFFA0, 0xFFA0),
    (0xFFF0, 0xFFF8),
    (0x1BCA0, 0x1BCA3),
    (0x1D173, 0x1D17A),
    (0xE0000, 0xE0000),
    (0xE0001, 0xE0001),
    (0xE0002, 0xE001F),
    (0xE0020, 0xE007F),
    (0xE0080, 0xE00FF),
    (0xE0100, 0xE01EF),
    (0xE01F0, 0xE0FFF),
)
# Controls, line breaks included, format characters, surrogates, private
# use, and code points Python does not know.
_REFUSED_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Co", "Cn"})


def normal(text: str) -> str:
    """Give the form two texts are compared in.

    NFKC, case folded, each run of white space made one space, the ends
    trimmed, and one full stop at the end taken off.
    """
    folded_text = folded(unicodedata.normalize("NFKC", text).casefold())
    return folded_text.removesuffix(".")


def folded(text: str) -> str:
    """Give the text with each run of white space made one space, ends trimmed."""
    return " ".join(text.split())


def hidden_character(text: str) -> str | None:
    """Name the first character a person cannot see, as `U+XXXX`, or give None.

    Refused: an ignorable code point, a character of a refused category,
    and white space other than the plain space, so every gap a person sees
    is one plain space.
    """
    for character in text:
        if _refused(character):
            return f"U+{ord(character):04X}"
    return None


def _refused(character: str) -> bool:
    code = ord(character)
    if any(first <= code <= last for first, last in IGNORABLE_RANGES):
        return True
    if unicodedata.category(character) in _REFUSED_CATEGORIES:
        return True
    return character.isspace() and character != " "
