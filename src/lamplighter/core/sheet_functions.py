"""The functions a sheet's formula may use, and what each of their inputs is.

A formula goes into an Excel file, and Excel runs some functions that reach
out of the file: `WEBSERVICE` asks an address, and could send your rows to it.
So a formula may use only what is listed here.
"""

from dataclasses import dataclass

# What an input is: a whole column, or one value, which may be worked out.
COLUMN = "column"
VALUE = "value"


@dataclass(frozen=True, slots=True)
class Inputs:
    """What a function takes: `first` once, then `more` as often as needed.

    `least` is how many it needs. `first` can hold some that are not needed.
    """

    first: tuple[str, ...]
    least: int
    more: tuple[str, ...] = ()

    def kind_of(self, place: int) -> str | None:
        """Say what the input at `place` is, or None when it takes no more."""
        if place < len(self.first):
            return self.first[place]
        if not self.more:
            return None
        return self.more[(place - len(self.first)) % len(self.more)]


def _values(least: int, most: int | None = None) -> Inputs:
    if most is None:
        return Inputs((VALUE,) * least, least, (VALUE,))
    return Inputs((VALUE,) * most, least)


# These take one column whole, as in `SUM([Price])`, or several values, as in
# `SUM([January], [February])`, which in a row are that row's own.
OVER_MANY = frozenset(
    [
        "SUM",
        "AVERAGE",
        "MIN",
        "MAX",
        "COUNT",
        "COUNTA",
        "COUNTBLANK",
        "MEDIAN",
        "MODE.SNGL",
        "PRODUCT",
        "STDEV.S",
        "STDEV.P",
        "VAR.S",
        "VAR.P",
        "GEOMEAN",
    ]
)

_WITH_COLUMNS = {
    "SUMIF": Inputs((COLUMN, VALUE, COLUMN), 2),
    "COUNTIF": Inputs((COLUMN, VALUE), 2),
    "AVERAGEIF": Inputs((COLUMN, VALUE, COLUMN), 2),
    "SUMIFS": Inputs((COLUMN, COLUMN, VALUE), 3, (COLUMN, VALUE)),
    "COUNTIFS": Inputs((COLUMN, VALUE), 2, (COLUMN, VALUE)),
    "AVERAGEIFS": Inputs((COLUMN, COLUMN, VALUE), 3, (COLUMN, VALUE)),
    "MAXIFS": Inputs((COLUMN, COLUMN, VALUE), 3, (COLUMN, VALUE)),
    "MINIFS": Inputs((COLUMN, COLUMN, VALUE), 3, (COLUMN, VALUE)),
    "SUMPRODUCT": Inputs((COLUMN,), 1, (COLUMN,)),
    "LARGE": Inputs((COLUMN, VALUE), 2),
    "SMALL": Inputs((COLUMN, VALUE), 2),
    "PERCENTILE.INC": Inputs((COLUMN, VALUE), 2),
    "QUARTILE.INC": Inputs((COLUMN, VALUE), 2),
    "RANK.EQ": Inputs((VALUE, COLUMN, VALUE), 2),
    "RANK.AVG": Inputs((VALUE, COLUMN, VALUE), 2),
    "XLOOKUP": Inputs((VALUE, COLUMN, COLUMN, VALUE, VALUE, VALUE), 3),
    "INDEX": Inputs((COLUMN, VALUE), 2),
    "MATCH": Inputs((VALUE, COLUMN, VALUE), 2),
}

_NUMBERS = {
    **dict.fromkeys(
        ["ABS", "INT", "SQRT", "EXP", "LN", "LOG10", "SIGN"], _values(1, 1)
    ),
    **dict.fromkeys(
        ["ROUND", "ROUNDUP", "ROUNDDOWN", "MOD", "POWER", "MROUND"], _values(2, 2)
    ),
    **dict.fromkeys(["CEILING", "FLOOR", "QUOTIENT"], _values(2, 2)),
    **dict.fromkeys(["TRUNC", "LOG"], _values(1, 2)),
    "PI": _values(0, 0),
    "PMT": _values(3, 5),
    "PV": _values(3, 5),
    "FV": _values(3, 5),
    "NPER": _values(3, 5),
    "RATE": _values(3, 6),
    "IPMT": _values(4, 6),
    "PPMT": _values(4, 6),
}

_CHOICES = {
    "IF": _values(2, 3),
    "IFS": Inputs((VALUE, VALUE), 2, (VALUE, VALUE)),
    "SWITCH": _values(3),
    "IFERROR": _values(2, 2),
    "IFNA": _values(2, 2),
    "AND": _values(1),
    "OR": _values(1),
    "XOR": _values(1),
    "NOT": _values(1, 1),
    **dict.fromkeys(
        ["ISBLANK", "ISNUMBER", "ISTEXT", "ISERROR", "ISNA"], _values(1, 1)
    ),
}

_TEXTS = {
    "CONCAT": _values(1),
    "CONCATENATE": _values(1),
    "TEXTJOIN": _values(3),
    "LEFT": _values(1, 2),
    "RIGHT": _values(1, 2),
    "MID": _values(3, 3),
    **dict.fromkeys(
        ["LEN", "LOWER", "UPPER", "PROPER", "TRIM", "VALUE"], _values(1, 1)
    ),
    "SUBSTITUTE": _values(3, 4),
    "FIND": _values(2, 3),
    "SEARCH": _values(2, 3),
    "TEXT": _values(2, 2),
    "EXACT": _values(2, 2),
}

_DAYS = {
    "TODAY": _values(0, 0),
    "DATE": _values(3, 3),
    **dict.fromkeys(["YEAR", "MONTH", "DAY", "ISOWEEKNUM"], _values(1, 1)),
    **dict.fromkeys(["WEEKDAY", "WEEKNUM"], _values(1, 2)),
    **dict.fromkeys(
        ["EDATE", "EOMONTH", "DAYS", "NETWORKDAYS", "WORKDAY"], _values(2, 2)
    ),
    "DATEDIF": _values(3, 3),
    "YEARFRAC": _values(2, 3),
}

FUNCTIONS: dict[str, Inputs] = {
    **{name: _values(1) for name in OVER_MANY},
    **_WITH_COLUMNS,
    **_NUMBERS,
    **_CHOICES,
    **_TEXTS,
    **_DAYS,
}

# What Excel can work out from the rows that a filter shows alone, with its number
# in `SUBTOTAL`. With these numbers rows hidden by hand are left out too.
OF_WHAT_SHOWS = {
    "AVERAGE": 101,
    "COUNT": 102,
    "COUNTA": 103,
    "MAX": 104,
    "MIN": 105,
    "PRODUCT": 106,
    "STDEV.S": 107,
    "STDEV.P": 108,
    "SUM": 109,
    "VAR.S": 110,
    "VAR.P": 111,
}

_COUNTS = frozenset(["COUNT", "COUNTA", "COUNTBLANK"])
_FIRST_ADDED_UP = frozenset(
    ["SUMIFS", "AVERAGEIFS", "MAXIFS", "MINIFS", "LARGE", "SMALL"]
    + ["PERCENTILE.INC", "QUARTILE.INC"]
)


def added_up[Input](name: str, inputs: tuple[Input, ...]) -> tuple[Input, ...]:
    """Give the inputs a function takes the numbers of, and passes over texts in."""
    if name == "SUMPRODUCT" or name in OVER_MANY - _COUNTS:
        return inputs
    if name in _FIRST_ADDED_UP:
        return inputs[:1]
    if name in ("SUMIF", "AVERAGEIF"):
        # Without a third input, the first is both looked in and added up.
        return inputs[2:] or inputs[:1]
    return ()
