"""Rewrites a formula that names cells, `=B2*C2`, into one that names columns.

A sheet's formula names columns, `=[Price]*[Count]`, so it holds for every row
and goes on holding when rows come and go. An Excel formula names places. It is
rewritten only when each place is one a column's name says exactly. Any other
formula is left alone, since one that is nearly the same gives a wrong number.
"""

import re
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field

from lamplighter.core.sheet_formula import (
    BadFormula,
    Named,
    Node,
    columns_in,
    read_formula,
    written,
)
from lamplighter.ports import NamedTable

# A row and a column, each counted from 1.
type Place = tuple[int, int]

_PLACE = r"\$?[A-Za-z]{1,3}\$?\d{1,7}"
_TOKEN = re.compile(
    rf"""(?P<text>"(?:[^"]|"")*")
    | (?P<other_tab>(?:'(?:[^']|'')+'|\[?[\w.\]]+)!)
    | (?P<in_table>[A-Za-z_\\][\w.]*\[(?:[^\[\]']|'.|\[(?:[^\[\]']|'.)*\])*\])
    | (?P<area>{_PLACE}:{_PLACE}(?![\w(.]))
    | (?P<columns>\$?[A-Za-z]{{1,3}}:\$?[A-Za-z]{{1,3}}(?![\w(.]))
    | (?P<cell>{_PLACE}(?![\w(.]))
    | (?P<name>[A-Za-z_][\w.]*)
    | (?P<number>\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|\.\d+)
    | (?P<sign>.)""",
    re.VERBOSE | re.DOTALL,
)
_CORNER = re.compile(r"\$?([A-Za-z]{1,3})\$?(\d+)")
_THIS_ROW = re.compile(r"\[#This Row\],\s*\[((?:[^\[\]']|'.)*)\]")
_FREE_ROW = re.compile(r"(?<![\w$.])(\$?[A-Za-z]{1,3})(\d{1,7})(?![\w(.])")
# Excel's own limit. A file made to do harm can hold more.
_MOST_CHARS = 8_192
_LAST_ROW = 1_048_576

# Excel wrote these before 2010, and still reads them.
_NEW_NAMES = {
    "STDEV": "STDEV.S",
    "STDEVP": "STDEV.P",
    "VAR": "VAR.S",
    "VARP": "VAR.P",
    "RANK": "RANK.EQ",
    "PERCENTILE": "PERCENTILE.INC",
    "QUARTILE": "QUARTILE.INC",
    "MODE": "MODE.SNGL",
}
# These pass over empty cells and texts, so it is the same to them where an
# area starts and ends round the rows. Any other function may count them.
_PASS_OVER_EMPTY = frozenset(
    ["SUM", "AVERAGE", "MIN", "MAX", "COUNT", "MEDIAN", "PRODUCT", "STDEV.S"]
    + ["STDEV.P", "VAR.S", "VAR.P", "LARGE", "SMALL", "SUMIF", "SUMIFS"]
    + ["AVERAGEIF", "AVERAGEIFS", "MAXIFS", "MINIFS"]
)
_TAKES_COLUMNS = _PASS_OVER_EMPTY | frozenset(
    ["COUNTA", "COUNTBLANK", "COUNTIF", "COUNTIFS", "SUMPRODUCT", "XLOOKUP"]
    + ["INDEX", "MATCH", "MODE.SNGL", "GEOMEAN", "PERCENTILE.INC", "QUARTILE.INC"]
    + ["RANK.EQ", "RANK.AVG"]
)


# These take one column by the place of another, and Excel lets the two start at
# different rows. Columns' names always stand for the same rows.
_ROW_BY_ROW = frozenset(
    ["SUMIF", "SUMIFS", "AVERAGEIF", "AVERAGEIFS", "MAXIFS", "MINIFS", "COUNTIFS"]
)


class _NotSaid(Exception):
    """Ends the rewriting of a formula. It never leaves this file."""


@dataclass(frozen=True, slots=True)
class Area:
    """Where a table's rows are in its tab, and what its columns are called.

    `rows` are the rows that hold something, in order. `filled` has, for each
    column of the tab, every row with something in it, in order. `known` holds
    what stands for a cell outside the rows: a number, or a formula in columns'
    names. `header` is the row their names stand in, when they are texts, which
    no sum counts. `elsewhere` has the tables of the other tabs by the tab's name in
    small letters, each with what a formula calls it.
    """

    columns: Mapping[int, str]
    rows: Sequence[int]
    header: int | None
    filled: Mapping[int, Sequence[int]]
    tables: Sequence[NamedTable] = ()
    known: Mapping[Place, str] = field(default_factory=dict[Place, str])
    elsewhere: "Mapping[str, Sequence[tuple[str, Area]]]" = field(
        default_factory=dict[str, "Sequence[tuple[str, Area]]"]
    )


@dataclass(frozen=True, slots=True)
class InNames:
    """A formula in columns' names, and the places it has the values of in it.

    `tables` are the tables of other tabs it uses, by what it calls them.
    """

    text: str
    used: tuple[Place, ...]
    tables: frozenset[str] = frozenset()


@dataclass(slots=True)
class _Said:
    """What a rewritten formula names: columns in order, each whole or one cell.

    `used` are the places outside the rows that something was put in for, and
    `spans` the first and last row of each area that was named. `beside` are the
    columns of other tabs' `tables` that it uses, each name by itself.
    """

    whole: list[bool] = field(default_factory=list[bool])
    used: list[Place] = field(default_factory=list[Place])
    spans: set[tuple[int, int]] = field(default_factory=set[tuple[int, int]])
    beside: dict[str, str] = field(default_factory=dict[str, str])
    tables: set[str] = field(default_factory=set[str])


def same_in_each_row(formula: str, row: int) -> str:
    """Write a formula with # for its own row, so equal ones can be told fast.

    `=B2*C2` in row 2 and `=B3*C3` in row 3 are both `=B#*C#`. A text in quotes
    stays as it is, since "B2" there is no place.
    """

    def marked(place: re.Match[str]) -> str:
        return f"{place[1]}#" if int(place[2]) == row else place[0]

    parts = formula.split('"')
    parts[::2] = [_FREE_ROW.sub(marked, part) for part in parts[::2]]
    return '"'.join(parts)


def column_number(letters: str) -> int:
    """Give the number of a column by its letters. A is 1."""
    number = 0
    for letter in letters.upper():
        number = number * 26 + ord(letter) - ord("A") + 1
    return number


def column_letters(number: int) -> str:
    """Give a column's letters by its number. 1 is A."""
    letters = ""
    while number:
        number, left = divmod(number - 1, 26)
        letters = chr(ord("A") + left) + letters
    return letters


def in_names(formula: str, area: Area, row: int | None) -> InNames | None:
    """Give the formula with columns' names, or None when they can't say it.

    `row` is the row it stands in, or None for one outside of the rows.
    """
    if len(formula) > _MOST_CHARS:
        return None
    said = _Said()
    try:
        text = "=" + _rewritten(formula, area, row, said)
    except _NotSaid:
        return None
    names = {name: name for name in area.columns.values()}
    tree = read_formula(text, names, row is not None, said.beside)
    if isinstance(tree, BadFormula):
        return None
    # `SUM(B2)` of one cell and `SUM([Price])` of all look alike once named.
    if [named.whole for named in columns_in(tree)] != said.whole:
        return None
    short = _shorter(text, tree, names, row is not None, said.beside)
    return InNames(short, tuple(said.used), frozenset(said.tables))


def _shorter(
    text: str,
    tree: Node,
    names: Mapping[str, str],
    in_row: bool,
    beside: Mapping[str, str],
) -> str:
    """Write `[Price]` for `[@Price]` where that still means the row's own."""
    short = text.replace("[@", "[")
    again = read_formula(short, names, in_row, beside)
    same = not isinstance(again, BadFormula) and _meaning(again) == _meaning(tree)
    return short if same else text


def _meaning(tree: Node) -> str:
    def said(named: Named) -> str:
        return f"[{named.column}{'*' if named.whole else ''}]"

    return written(tree, said)


def _rewritten(formula: str, area: Area, row: int | None, said: _Said) -> str:
    body = formula.strip().removeprefix("=").replace("_xlfn.", "").replace("_xlws.", "")
    tokens = [(m.lastgroup or "", m[0]) for m in _TOKEN.finditer(body)]
    functions = {
        _function(text)
        for (kind, text), after in zip(tokens, [*tokens[1:], ("", "")], strict=True)
        if kind == "name" and after[1] == "("
    }
    exact = not (functions & _TAKES_COLUMNS) <= _PASS_OVER_EMPTY
    out: list[str] = []
    for tab, kind, text in _with_tabs(tokens):
        match kind:
            case _ if tab is not None:
                out.append(_elsewhere(tab, kind, text, area, exact, said))
            case "cell":
                out.append(_cell(text, area, row, said))
            case "area":
                out.append(_area(text, area, row, exact, said))
            case "columns":
                first, last = text.replace("$", "").split(":")
                out.append(_whole(first, last, 1, _LAST_ROW, area, exact, said))
            case "in_table":
                out.append(_in_table(text, area, row, said))
            case "name":
                out.append(_function(text))
            case "sign" if text in "[]{}#@!:;":
                raise _NotSaid
            case _:
                out.append(text)
    if functions & _ROW_BY_ROW and len(said.spans) > 1:
        raise _NotSaid
    return "".join(out)


def _with_tabs(
    tokens: Iterable[tuple[str, str]],
) -> Iterator[tuple[str | None, str, str]]:
    """Give each token with the tab that is named before it, in small letters."""
    left = iter(tokens)
    for kind, text in left:
        if kind == "other_tab":
            tab = text[:-1].strip("'").replace("''", "'").casefold()
            after = next(left, ("", ""))
            yield tab, after[0], after[1]
        else:
            yield None, kind, text


def _elsewhere(
    tab: str, kind: str, text: str, area: Area, exact: bool, said: _Said
) -> str:
    """Name a whole column of a table in another tab, or a sum that is in that tab."""
    for table, other in area.elsewhere.get(tab, ()):
        there = _Said()
        try:
            match kind:
                case "area":
                    found = _area(text, other, None, exact, there)
                case "columns":
                    first, last = text.replace("$", "").split(":")
                    found = _whole(first, last, 1, _LAST_ROW, other, exact, there)
                case "cell":
                    found = _cell(text, other, None, there)
                case _:
                    raise _NotSaid
        except _NotSaid:
            continue
        # A typed number there is one a person changes there, so it isn't copied.
        if "[" not in found:
            raise _NotSaid
        said.whole += there.whole
        said.spans |= there.spans
        said.tables.add(table)
        names = [*other.columns.values()]
        said.beside |= {f"{table}!{name}": f"{table}!{name}" for name in names}
        return found.replace("[", f"[{table}!")
    raise _NotSaid


def _function(name: str) -> str:
    return _NEW_NAMES.get(name.upper(), name.upper())


def _corner(place: str) -> tuple[int, int]:
    found = _CORNER.fullmatch(place)
    if found is None:
        raise _NotSaid
    return int(found[2]), column_number(found[1])


def _cell(place: str, area: Area, row: int | None, said: _Said) -> str:
    at_row, column = _corner(place)
    if at_row == row and column in area.columns:
        said.whole.append(False)
        return f"[@{area.columns[column]}]"
    in_rows = (
        column in area.columns
        and bool(area.rows)
        and area.rows[0] <= at_row <= area.rows[-1]
    )
    known = None if in_rows else area.known.get((at_row, column))
    if known is None:
        raise _NotSaid
    # A formula put in place of a cell names whole columns only.
    said.whole += [True] * known.count("[")
    said.used.append((at_row, column))
    return known


def _area(text: str, area: Area, row: int | None, exact: bool, said: _Said) -> str:
    """Name a whole column for `B2:B9`, or each cell of the row for `B2:D2`."""
    (top, left), (bottom, right) = map(_corner, text.split(":"))
    if top == bottom == row and left < right:
        columns = [area.columns.get(at) for at in range(left, right + 1)]
        if None in columns:
            raise _NotSaid
        said.whole += [False] * len(columns)
        return ",".join(f"[@{name}]" for name in columns)
    letters = column_letters(left), column_letters(right)
    return _whole(*letters, top, bottom, area, exact, said)


def _whole(
    first: str, last: str, top: int, bottom: int, area: Area, exact: bool, said: _Said
) -> str:
    column = column_number(first)
    if column != column_number(last) or column not in area.columns or not area.rows:
        raise _NotSaid
    start, end = area.rows[0], area.rows[-1]
    if top > start or bottom < end:
        raise _NotSaid
    if exact and ((top, bottom) != (start, end) or len(area.rows) != end - start + 1):
        raise _NotSaid
    # Something else in the area, such as the total itself, would be left out.
    filled = area.filled.get(column, ())
    above, at = bisect_left(filled, top), bisect_left(filled, start)
    names_only = at == above or (at == above + 1 and filled[above] == area.header)
    if bisect_right(filled, bottom) > bisect_right(filled, end) or not names_only:
        raise _NotSaid
    said.spans.add((top, bottom))
    said.whole.append(True)
    return f"[{area.columns[column]}]"


def _in_table(text: str, area: Area, row: int | None, said: _Said) -> str:
    """Name a column that the formula names by Excel's own table."""
    name, _, inside = text[:-1].partition("[")
    this_row = _THIS_ROW.fullmatch(inside)
    wanted = this_row[1] if this_row else inside.removeprefix("@").strip("[]")
    wanted = re.sub(r"'(.)", r"\1", wanted)
    for table in area.tables:
        if table.name.casefold() != name.casefold() or wanted not in table.columns:
            continue
        at = column_letters(table.first_column + table.columns.index(wanted))
        if this_row or inside.startswith("@"):
            if row is None or not table.first_row <= row <= table.last_row:
                raise _NotSaid
            return _cell(f"{at}{row}", area, row, said)
        # Excel's table may hold an empty row, which a function could count.
        return _whole(at, at, table.first_row, table.last_row, area, True, said)
    raise _NotSaid
