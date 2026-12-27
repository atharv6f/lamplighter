"""The lists of a Word file: which list each item is in, and its mark."""

# lxml, which python-docx builds on, comes without types.
# pyright: reportUnknownMemberType=false, reportPrivateUsage=false
# pyright: reportUnknownVariableType=false

from docx.document import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from docx.shared import Length, Twips
from docx.text.paragraph import Paragraph

# Word keeps nine levels.
_LEVELS = 9
_STEP = 360
# Above the ids that Word's own first file uses.
_BULLETS = 90
_NUMBERS = 91
_FIRST_LIST = 100
_SIGNS = ("•", "◦", "▪")


class WordLists:
    """Puts items in lists. A list goes on until a part that is no item."""

    def __init__(self, file: Document) -> None:
        """Add the two kinds of list to the file, which has none of them used."""
        self._numbering = file.part.numbering_part.element
        for number, sign in ((_BULLETS, _bullet), (_NUMBERS, _number)):
            levels = "".join(_level(level, sign(level)) for level in range(_LEVELS))
            kind = parse_xml(
                f'<w:abstractNum {nsdecls("w")} w:abstractNumId="{number}">'
                f'<w:multiLevelType w:val="hybridMultilevel"/>{levels}</w:abstractNum>'
            )
            # Word wants every kind of list before the first list.
            self._numbering.insert(0, kind)
        self._lists = 0
        self._open: list[tuple[str, int]] = []
        self._last: Paragraph | None = None

    def end(self, room: Length) -> None:
        """End the open list with room after it, so that the next item starts anew."""
        if self._last is not None:
            self._last.paragraph_format.space_after = room
        self._open, self._last = [], None

    def place(
        self, paragraph: Paragraph, mark: str, depth: int, start: int | None
    ) -> None:
        """Put the item in its list, `depth` steps in, or in a new one there."""
        self._last = paragraph
        level = min(depth, len(self._open), _LEVELS - 1)
        del self._open[level + 1 :]
        if (
            len(self._open) == level
            or self._open[level][0] != mark
            or start is not None
        ):
            del self._open[level:]
            self._open.append(
                (mark, self._new_list(mark, level, 1 if start is None else start))
            )
        if mark == "box":
            # The box stands in the text, where it can be ticked.
            paragraph.paragraph_format.left_indent = Twips(_STEP * (level + 1))
            paragraph.paragraph_format.first_line_indent = Twips(-_STEP)
            return
        listed = paragraph._element.get_or_add_pPr().get_or_add_numPr()
        listed.get_or_add_ilvl().val = level
        listed.get_or_add_numId().val = self._open[level][1]

    def _new_list(self, mark: str, level: int, start: int) -> int:
        number = _FIRST_LIST + self._lists
        self._lists += 1
        kind = _NUMBERS if mark == "number" else _BULLETS
        self._numbering.append(
            parse_xml(
                f'<w:num {nsdecls("w")} w:numId="{number}">'
                f'<w:abstractNumId w:val="{kind}"/>'
                f'<w:lvlOverride w:ilvl="{level}">'
                f'<w:startOverride w:val="{start}"/></w:lvlOverride></w:num>'
            )
        )
        return number


def _level(level: int, sign: str) -> str:
    left = _STEP * (level + 1)
    return (
        f'<w:lvl w:ilvl="{level}"><w:start w:val="1"/>{sign}<w:lvlJc w:val="left"/>'
        f'<w:pPr><w:ind w:left="{left}" w:hanging="{_STEP}"/></w:pPr></w:lvl>'
    )


def _bullet(level: int) -> str:
    sign = _SIGNS[level % len(_SIGNS)]
    return f'<w:numFmt w:val="bullet"/><w:lvlText w:val="{sign}"/>'


def _number(level: int) -> str:
    return f'<w:numFmt w:val="decimal"/><w:lvlText w:val="%{level + 1}."/>'
