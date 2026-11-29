"""Finds a character that would not show as itself, in text that your yes is to."""

import unicodedata

# Characters Unicode says a reader may leave unseen, whose category is not
# one of those below: a combining joiner, Hangul fillers, Khmer vowels
# that are not written, Mongolian and other variation selectors, and the
# tag characters. From DerivedCoreProperties' Default_Ignorable_Code_Point.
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
# Format characters, line and paragraph separators, private use, and code
# points with no character yet: none of them shows as what it is.
_UNSEEN_CATEGORIES = {"Cc", "Cf", "Zl", "Zp", "Co", "Cn"}


def unseen_character(text: str, allowed: str = "\t\n") -> str | None:
    """Name the first character of the text that would not show as itself, if any.

    Each character of `allowed` shows as itself where the text is shown.
    """
    for place, character in enumerate(text, start=1):
        if character in allowed:
            continue
        code = ord(character)
        unseen = unicodedata.category(character) in _UNSEEN_CATEGORIES
        if unseen or any(low <= code <= high for low, high in _IGNORABLE):
            return f"the character U+{code:04X} at place {place}"
    return None
