"""Reads a CSV file into cells, with its numbers and days as numbers and days.

Every cell of such a file is a text. A column is read as numbers only when all
of it reads so, because half a column of numbers adds up to a wrong total.
"""

import csv
import io
import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from lamplighter.ports import MOST_WORKBOOK_CELLS, ReadCell, ReadTab

_SEPARATORS = (",", ";", "\t", "|")
# The lines looked at to find what separates the cells.
_LOOKED_AT = 20
# The csv module refuses longer cells, and an Excel cell holds no more.
_MOST_CELL_CHARS = 32_767
# From here on a number loses digits, so it is more likely an account's number.
_MOST_DIGITS = 15

# An amount as it is written with a point before the decimals, and with a comma.
_WITH_POINT, _WITH_COMMA = (
    re.compile(
        r"(?P<minus>[-\u2212]?)(?P<sign>[$€£¥₹]?)\s?"
        rf"(?P<whole>\d{{1,3}}(?:[{between}]\d{{3}})+|\d+)"
        rf"(?:{point}(?P<rest>\d+))?\s?(?P<after>[$€£¥₹%]?)"
    )
    for between, point in ((r",\s'", r"\."), (r".\s'", ","))
)
_DAY = re.compile(r"(\d{1,4})([-/.])(\d{1,2})\2(\d{1,4})(?:[T ]\d{2}:\d{2}(:\d{2})?)?")
# Where the year, the month and the day stand, in each way to write a day.
_DAY_ORDERS = ((0, 1, 2), (2, 0, 1), (2, 1, 0))
_TICKS = {"true": True, "false": False}


@dataclass(frozen=True, slots=True)
class _Typed:
    """What a column's texts say, once all of them say it the same way."""

    values: tuple[bool | int | float | str, ...]
    format: str = ""
    is_day: bool = False


def csv_tab(name: str, text: str) -> ReadTab | None:
    """Give the cells of a CSV file, or None when the text is no table."""
    first = [line for line in text.splitlines()[:_LOOKED_AT] if line.strip()]
    separator = max(_SEPARATORS, key=lambda sign: _evenness(first, sign))
    rows = _rows(text, separator) if _evenness(first, separator) else None
    if rows is None:
        return None
    # A file has semicolons between its cells where a comma is in the numbers.
    comma_first = separator == ";"
    columns: dict[int, list[tuple[int, str]]] = defaultdict(list)
    for row, cells in enumerate(rows, 1):
        for column, cell in enumerate(cells, 1):
            if cell.strip():
                columns[column].append((row, cell.strip()))
    read = [each for at in columns for each in _column(at, columns[at], comma_first)]
    return ReadTab(name, tuple(sorted(read, key=lambda cell: (cell.row, cell.column))))


def _rows(text: str, separator: str) -> list[list[str]] | None:
    try:
        rows = list(csv.reader(io.StringIO(text), delimiter=separator, strict=True))
    except csv.Error:
        # A quote is left open, or a cell is longer than one can be.
        return None
    if sum(map(len, rows)) > MOST_WORKBOOK_CELLS:
        return None
    if any(len(cell) > _MOST_CELL_CHARS for row in rows for cell in row):
        return None
    return rows


def _evenness(lines: Sequence[str], sign: str) -> int:
    """Say how much a sign looks like what separates cells: once in most lines."""
    try:
        widths = [len(row) for row in csv.reader(lines, delimiter=sign)]
    except csv.Error:
        return 0
    wide = [width for width in widths if width > 1]
    return min(wide) * len(wide) if len(wide) * 2 > len(widths) else 0


def _column(
    column: int, cells: Sequence[tuple[int, str]], comma_first: bool
) -> list[ReadCell]:
    """Give a column's cells. Its first one may be its name, and says nothing."""
    typed = _typed([text for _, text in cells], comma_first)
    skipped = 0
    if typed is None and len(cells) > 1:
        typed = _typed([text for _, text in cells[1:]], comma_first)
        skipped = 1
    if typed is None:
        return [ReadCell(row, column, text) for row, text in cells]
    named = [ReadCell(row, column, text) for row, text in cells[:skipped]]
    return named + [
        ReadCell(row, column, value, None, typed.format, typed.is_day)
        for (row, _), value in zip(cells[skipped:], typed.values, strict=True)
    ]


def _typed(texts: Sequence[str], comma_first: bool) -> _Typed | None:
    return _ticks(texts) or _days(texts) or _amounts(texts, comma_first)


def _ticks(texts: Sequence[str]) -> _Typed | None:
    ticks = [_TICKS.get(text.casefold()) for text in texts]
    said = tuple(tick for tick in ticks if tick is not None)
    return _Typed(said) if len(said) == len(texts) else None


def _days(texts: Sequence[str]) -> _Typed | None:
    """Read days, once the column itself says which number is the month.

    1/2/2026 is in January or in February. A column with a day past the 12th
    tells which, and one with none is left as it is written.
    """
    found = [_DAY.fullmatch(text) for text in texts]
    parts = [(int(m[1]), int(m[3]), int(m[4])) for m in found if m is not None]
    if len(parts) != len(texts):
        return None
    fits: set[tuple[str, ...]] = set()
    for year, month, day in _DAY_ORDERS:
        days = [_day(each[year], each[month], each[day]) for each in parts]
        said = tuple(each for each in days if each is not None)
        if len(said) == len(days):
            fits.add(said)
    # Read either way the days can be the same, as 1/1/2026 is.
    return _Typed(fits.pop(), is_day=True) if len(fits) == 1 else None


def _day(year: int, month: int, day: int) -> str | None:
    if year < 1000:
        return None
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def _amounts(texts: Sequence[str], comma_first: bool) -> _Typed | None:
    """Read amounts, all written in one way.

    1,234 is a thousand and more in one land and a little over one in another.
    `comma_first` says which reading comes first when both fit.
    """
    ways = (_WITH_COMMA, _WITH_POINT) if comma_first else (_WITH_POINT, _WITH_COMMA)
    for way in ways:
        found = [way.fullmatch(text) for text in texts]
        said = [match for match in found if match is not None]
        if len(said) == len(texts):
            return None if any(map(_is_code, said)) else _with_format(said)
    return None


def _is_code(match: re.Match[str]) -> bool:
    """Say whether digits are a code, such as 02139, and no amount."""
    whole = _digits(match)
    return (len(whole) > 1 and whole[0] == "0") or len(whole) > _MOST_DIGITS


def _with_format(said: Sequence[re.Match[str]]) -> _Typed | None:
    signs = {match["sign"] or match["after"] for match in said}
    # A plain number among percents may be a share already, 0.15.
    if len(signs - {""}) > 1 or signs == {"", "%"}:
        return None
    sign = max(signs)
    decimals = max(len(match["rest"] or "") for match in said)
    places = f"0.{'0' * decimals}" if decimals else "0"
    shown = f"{places}%" if sign == "%" else f'"{sign}"#,##{places}' if sign else places
    return _Typed(tuple(_number(match, sign == "%") for match in said), shown)


def _digits(match: re.Match[str]) -> str:
    return re.sub(r"\D", "", match["whole"])


def _number(match: re.Match[str], percent: bool) -> int | float:
    whole, rest = _digits(match), match["rest"]
    value = float(f"{whole}.{rest}") if rest else int(whole)
    if match["minus"]:
        value = -value
    # Rounded, since 7 / 100 and such leave a tail of digits behind.
    return round(value / 100, _MOST_DIGITS) if percent else value
