"""Reads a formula that names columns, such as `=[Price]*[Count]`.

A formula is kept as a tree with the columns' ids in it, so it still holds
after a column gets another name or place. The tree can be written with the
names again for you and the model, or with places, `=B2*C2`, for Excel.
A whole column of another table is named with its table: `[Costs!Price]`.
"""

import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, replace

from lamplighter.core.sheet_functions import COLUMN, FUNCTIONS, OVER_MANY, added_up

# Excel's limits are 8,192 characters and 64 levels.
MOST_FORMULA_CHARS = 2_000
_DEEPEST = 32

_TOKEN = re.compile(
    r"""\s*(?:
      (?P<number>\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)
    | (?P<text>"(?:[^"]|"")*"|'(?:[^']|'')*')
    | (?P<column>\[[^\[\]]*\])
    | (?P<name>[A-Za-z_][A-Za-z0-9_.]*)
    | (?P<sign><>|<=|>=|[-+*/^&=<>%(),])
    )""",
    re.VERBOSE,
)
# A model that was not told this made a second table, and typed the sums in it.
_OWN_TABLE = (
    "Put a sum of a table's rows in that table's own `numbers`, with the column alone"
    " in [ ], such as =SUM([Amount]). A column of another table has that table's name"
    " before it, and goes in a function: =SUM([Costs!Amount])."
)
# A sum of some rows, by the day it is, is asked for often, and a model that
# can't find how writes a test inside SUMPRODUCT.
_SOME_ROWS = (
    " To add up only some rows, use SUMIFS with each test as a text, such as"
    ' =SUMIFS([Price],[Day],">="&TODAY()-WEEKDAY(TODAY(),3)) for this week.'
)
_BETWEEN = frozenset(["+", "-", "*", "/", "^", "&", "=", "<>", "<", ">", "<=", ">="])


@dataclass(frozen=True, slots=True)
class Plain:
    """A number, a text in quotes, or TRUE or FALSE, as it is written."""

    text: str


@dataclass(frozen=True, slots=True)
class Named:
    """A column. `whole` is all of it, and else the cell in the formula's own row.

    `at` says that the row's own cell was asked for by name: `[@Price]`.
    """

    column: str
    at: bool = False
    whole: bool = False


@dataclass(frozen=True, slots=True)
class Call:
    """A function with its inputs."""

    name: str
    inputs: tuple["Node", ...]


@dataclass(frozen=True, slots=True)
class Joined:
    """Things and the signs between, before or after them, in the order written.

    Excel's own order of working out holds when it is written out again, so
    the tree doesn't have to know it.
    """

    pieces: tuple["Node | str", ...]


@dataclass(frozen=True, slots=True)
class Group:
    """What stands in round brackets."""

    inside: "Node"


type Node = Plain | Named | Call | Joined | Group


@dataclass(frozen=True, slots=True)
class BadFormula:
    """Why a formula can't be used, as a sentence a model can act on."""

    why: str


class _Wrong(Exception):
    """Ends the reading of a formula. It never leaves this file."""


def read_formula(
    text: str,
    columns: Mapping[str, str],
    in_row: bool,
    beside: Mapping[str, str] | None = None,
) -> Node | BadFormula:
    """Read a formula of a row, or of a total when `in_row` is not set.

    `columns` gives each column's id by its name. A name is found whatever its
    capitals. `beside` gives those of other tables, as `Costs!Price`.
    """
    beside = beside or {}
    # A table may be found by two names, and one is enough to say.
    others = {part_id: name for name, part_id in beside.items()}.values()
    if len(text) > MOST_FORMULA_CHARS:
        return BadFormula(f"A formula is at most {MOST_FORMULA_CHARS} long.")
    ids = {plain_name(name): part_id for name, part_id in beside.items()}
    ids |= {plain_name(name): part_id for name, part_id in columns.items()}

    def id_of(name: str) -> str:
        # Excel puts a name with a space in quotes: 'My costs'!Price.
        found = ids.get(plain_name(name)) or ids.get(plain_name(name.replace("'", "")))
        if found is None:
            there = ", ".join(f"[{each}]" for each in (*columns, *others))
            raise _Wrong(
                f"There is no column [{name}]. The columns are {there}. {_OWN_TABLE}"
            )
        return found

    tree = _read(text, id_of, in_row)
    if isinstance(tree, BadFormula):
        return tree
    return _wrong_beside(tree, {i: name for name, i in beside.items()}) or tree


def _wrong_beside(tree: Node, beside: Mapping[str, str]) -> BadFormula | None:
    """Say what is wrong in how a formula uses columns of other tables."""
    for named in columns_in(tree):
        if named.column in beside and not named.whole:
            name = beside[named.column]
            return BadFormula(
                f"[{name}] is a column of another table, which has no cell in this"
                f" row. Put it in a function, such as SUM([{name}]) or SUMIFS."
            )
    for call in calls_in(tree):
        tables = {
            beside.get(each.column, "").partition("!")[0]
            for each in call.inputs
            if isinstance(each, Named) and each.whole
        }
        if len(tables) > 1 and call.name not in OVER_MANY:
            return BadFormula(f"The columns in {call.name} have to be of one table.")
    return None


def read_saved_formula(text: str, in_row: bool) -> Node | BadFormula:
    """Read a formula as `saved_formula` wrote it, with ids for names.

    An id is longer than most names, so how long it may be was asked before.
    """
    return _read(text, lambda part_id: part_id, in_row)


def saved_formula(tree: Node) -> str:
    """Write the formula with the columns' ids, to be saved."""
    return "=" + written(tree, lambda named: _in_brackets(named, named.column))


def shown_formula(tree: Node, names: Mapping[str, str]) -> str:
    """Write the formula with the columns' names, by their ids.

    A column that is gone is `[?]`.
    """
    return "=" + written(
        tree, lambda named: _in_brackets(named, names.get(named.column, "?"))
    )


def plain_name(name: str) -> str:
    """Give a column's name in the form two names are compared in."""
    return " ".join(name.split()).casefold()


def written(
    node: Node,
    column: Callable[[Named], str],
    call: Callable[[Call], str | None] = lambda _: None,
) -> str:
    """Write a tree out. `column` writes a column, and `call` may write a function."""
    match node:
        case Plain():
            return node.text
        case Named():
            return column(node)
        case Group():
            return f"({written(node.inside, column, call)})"
        case Joined():
            return "".join(
                piece if isinstance(piece, str) else written(piece, column, call)
                for piece in node.pieces
            )
        case Call():
            inputs = ",".join(written(each, column, call) for each in node.inputs)
            return call(node) or f"{node.name}({inputs})"


def columns_in(node: Node) -> Iterator[Named]:
    """Give each column the tree names, in the order written."""
    match node:
        case Named():
            yield node
        case Plain():
            return
        case _:
            for each in _under(node):
                yield from columns_in(each)


def calls_in(node: Node) -> Iterator[Call]:
    """Give each function that isn't inside another one that uses a whole column."""
    if isinstance(node, Call) and any(
        isinstance(each, Named) and each.whole for each in node.inputs
    ):
        yield node
    elif isinstance(node, Call | Joined | Group):
        for each in _under(node):
            yield from calls_in(each)


def columns_added_up(node: Node) -> frozenset[str]:
    """Give the columns the tree adds up, or takes the middle, least or most of.

    In a column of texts Excel finds no numbers, and gives 0 without a word.
    """
    if not isinstance(node, Call | Joined | Group):
        return frozenset()
    found = frozenset[str]().union(*map(columns_added_up, _under(node)))
    if isinstance(node, Call):
        added = added_up(node.name, node.inputs)
        found |= {
            each.column for each in added if isinstance(each, Named) and each.whole
        }
    return found


def _under(node: Call | Joined | Group) -> tuple[Node, ...]:
    match node:
        case Call():
            return node.inputs
        case Joined():
            return tuple(each for each in node.pieces if not isinstance(each, str))
        case Group():
            return (node.inside,)


def _in_brackets(named: Named, name: str) -> str:
    return f"[@{name}]" if named.at else f"[{name}]"


def _read(text: str, id_of: Callable[[str], str], in_row: bool) -> Node | BadFormula:
    body = text.strip().removeprefix("=")
    try:
        reader = _Reader(_tokens(body), id_of)
        tree = reader.thing(0)
        if reader.now() is not None:
            raise _Wrong(f"{reader.now()} is not expected there.")
        return _bound(tree, in_row)
    except _Wrong as wrong:
        return BadFormula(str(wrong))


def _tokens(body: str) -> list[str]:
    found: list[str] = []
    at, end = 0, len(body.rstrip())
    while at < end:
        token = _TOKEN.match(body, at)
        if token is None:
            left = body[at:].strip()[:20]
            raise _Wrong(
                f"{left} can't be read. A column's name goes in [ ]. {_OWN_TABLE}"
            )
        found.append(_in_double_quotes(token[token.lastgroup or 0]))
        at = token.end()
    return found


def _in_double_quotes(token: str) -> str:
    # A model takes single quotes to stay clear of the JSON's own. They mean
    # nothing else in a formula here, so the text is plain.
    if not token.startswith("'"):
        return token
    text = token[1:-1].replace("''", "'").replace('"', '""')
    return f'"{text}"'


class _Reader:
    """Goes through the tokens of one formula, one after the other."""

    def __init__(self, tokens: list[str], id_of: Callable[[str], str]) -> None:
        self._tokens = tokens
        self._place = 0
        self._id_of = id_of

    def now(self) -> str | None:
        """Give the token that comes next, or None at the end."""
        left = self._place < len(self._tokens)
        return self._tokens[self._place] if left else None

    def _take(self) -> str:
        token = self.now()
        if token is None:
            raise _Wrong("The formula ends too early.")
        self._place += 1
        return token

    def _expect(self, sign: str) -> None:
        token = self._take()
        if token != sign:
            raise _Wrong(f"{sign} is missing before {token}.")

    def _is_column(self, name: str) -> bool:
        try:
            self._id_of(name)
        except _Wrong:
            return False
        return True

    def thing(self, depth: int) -> Node:
        """Read up to the end, or to a comma or bracket that isn't its own."""
        if depth > _DEEPEST:
            raise _Wrong(f"A formula goes at most {_DEEPEST} levels deep.")
        pieces: list[Node | str] = []
        while True:
            while self.now() in ("+", "-"):
                pieces.append(self._take())
            pieces.append(self._single(depth))
            while self.now() == "%":
                pieces.append(self._take())
            if self.now() not in _BETWEEN:
                break
            pieces.append(self._take())
        only = pieces[0]
        if len(pieces) == 1 and not isinstance(only, str):
            return only
        return Joined(tuple(pieces))

    def _single(self, depth: int) -> Node:
        token = self._take()
        if token == "(":
            inside = self.thing(depth + 1)
            self._expect(")")
            return Group(inside)
        if token.startswith("["):
            name = token[1:-1].strip()
            return Named(self._id_of(name.removeprefix("@").strip()), name[:1] == "@")
        if token[0] == '"' or token[0].isdigit() or token[0] == ".":
            return Plain(token)
        if token.upper() in ("TRUE", "FALSE") and self.now() != "(":
            return Plain(token.upper())
        if token[0].isalpha() or token[0] == "_":
            return self._call(token, depth)
        raise _Wrong(f"{token} is not expected there.")

    def _call(self, token: str, depth: int) -> Call:
        name = token.upper()
        if self.now() != "(":
            if self._is_column(token):
                raise _Wrong(f"{token} is a column, so write it as [{token}].")
            raise _Wrong(
                f"{name} is no column. A column's name goes in [ ]. {_OWN_TABLE}"
            )
        self._take()
        inputs: list[Node] = []
        if self.now() != ")":
            inputs.append(self.thing(depth + 1))
            while self.now() == ",":
                self._take()
                inputs.append(self.thing(depth + 1))
        self._expect(")")
        return Call(name, tuple(inputs))


def _bound(node: Node, in_row: bool) -> Node:
    """Give the tree with each column marked as whole or as the row's own cell."""
    match node:
        case Plain():
            return node
        case Named():
            if in_row:
                return node
            raise _Wrong(
                "Outside of a row, a column goes in a function, such as SUM([Price])."
            )
        case Group():
            return Group(_bound(node.inside, in_row))
        case Joined():
            return Joined(
                tuple(
                    piece if isinstance(piece, str) else _bound(piece, in_row)
                    for piece in node.pieces
                )
            )
        case Call():
            return _bound_call(node, in_row)


def _bound_call(node: Call, in_row: bool) -> Call:
    if node.name not in FUNCTIONS:
        raise _Wrong(f"{node.name} can't be used in a sheet.")
    if node.name in OVER_MANY:
        return _bound_over_many(node, in_row)
    takes = FUNCTIONS[node.name]
    if len(node.inputs) < takes.least:
        raise _Wrong(f"{node.name} needs at least {takes.least} inputs.")
    bound: list[Node] = []
    for place, each in enumerate(node.inputs):
        kind = takes.kind_of(place)
        if kind is None:
            raise _Wrong(f"{node.name} takes at most {len(takes.first)} inputs.")
        whole = kind == COLUMN
        bound.append(_whole(node.name, each) if whole else _bound(each, in_row))
    if takes.more and (len(bound) - len(takes.first)) % len(takes.more):
        raise _Wrong(f"{node.name} is missing its last input.")
    return Call(node.name, tuple(bound))


def _bound_over_many(node: Call, in_row: bool) -> Call:
    """Give SUM and its like, over one whole column or over several values."""
    if not node.inputs:
        raise _Wrong(f"{node.name} needs a column.")
    if len(node.inputs) == 1:
        only = node.inputs[0]
        # `SUM([@Price])` asks for this row, though it is the same as `[@Price]`.
        if isinstance(only, Named) and only.at:
            return Call(node.name, (_bound(only, in_row),))
        return Call(node.name, (_whole(node.name, only),))
    if in_row:
        return Call(node.name, tuple(_bound(each, in_row) for each in node.inputs))
    return Call(
        node.name,
        tuple(
            _whole(node.name, each) if isinstance(each, Named) else _bound(each, in_row)
            for each in node.inputs
        ),
    )


_ADDS_UP = ("SUM", "SUMPRODUCT")


def _whole(function: str, node: Node) -> Named:
    if isinstance(node, Named) and not node.at:
        return replace(node, whole=True)
    raise _Wrong(
        f"{function} takes a whole column there, written alone, such as [Price]."
        " Make a column for what has to be worked out in each row first."
        f"{_SOME_ROWS if function in _ADDS_UP else ''}"
    )
