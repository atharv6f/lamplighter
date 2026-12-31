"""Writes a sheet's values the way you read them: `$1,234.50`, `January 11`.

The app, the model and an Excel file all follow these rules, so a number
reads the same wherever you see it.
"""

from collections.abc import Iterable
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from lamplighter.core.sheet import MOST_AMOUNT, CellForm, SheetColumn
from lamplighter.ports import CellError, WorkedOut

# Written here and not taken from strftime, whose names follow the machine's
# own language.
_MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
# As many digits as a number keeps in Excel. More would show 0.1 + 0.2 as
# 0.30000000000000004.
_DIGITS = 15

_ERRORS = {
    "#DIV/0!": "Divides by zero",
    "#CIRC!": "Needs its own answer",
    "#REF!": "A column is gone",
    "#N/A": "Not found",
    "#NAME?": "Can't be worked out",
    "#VALUE!": "Not a number",
    "#NUM!": "No such number",
    "not worked out": "Not worked out",
}


def error_words(error: CellError) -> str:
    """Say what is wrong in a cell that has no answer."""
    return _ERRORS.get(error.code, "Can't be worked out")


def shown(value: WorkedOut, form: CellForm, this_year: int, sign: bool = True) -> str:
    """Write one value. `sign` says whether money gets its currency's sign.

    In a column the sign is left out, since it would be the same in each row.
    A day has its year only when that isn't this one.
    """
    match value:
        case None:
            return ""
        case CellError():
            return error_words(value)
        case bool():
            return "Yes" if value else "No"
        case int() | float():
            return _amount(value, form, sign)
        case str():
            return _day(value, this_year) if form.type == "date" else value


def worked_shown(
    value: WorkedOut, form: CellForm, this_year: int, sign: bool = True
) -> str:
    """Write what a formula came to.

    It has two decimals at most when nobody said how many, since a division has
    fifteen that mean nothing: 7.43 and not 7.42857142857143. A value that was
    typed is never cut, because what you see is what you go on typing in.
    """
    if type(value) is float and decimals_of(form) is None and abs(value) < MOST_AMOUNT:
        value = _short(value, 100 if form.type == "percent" else 1)
    return shown(value, form, this_year, sign)


def cell_shown(
    value: WorkedOut, column: SheetColumn, this_year: int, sign: bool = True
) -> str:
    """Write a cell of a column, whether it was typed or worked out."""
    write = shown if column.formula is None else worked_shown
    return write(value, column.form, this_year, sign)


def _short(value: float, times: int) -> float:
    """Round to two decimals of `times` the value, or to two digits of a small one."""
    exact = Decimal(repr(value)) * times
    # Where the first digit stands: 0 for 7.4, and -4 for 0.00097.
    first = exact.adjusted() if exact else 0
    places = max(2, 1 - first)
    return float(exact.quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP) / times)


def _amount(value: int | float, form: CellForm, sign: bool) -> str:
    digits = f"{value:.{_DIGITS}g}"
    if abs(value) > MOST_AMOUNT:
        # A formula can come to a number of 300 digits, most of them made up.
        return digits.upper()
    exact = Decimal(digits)
    if form.type == "percent":
        exact *= 100
    # A half goes away from zero, as in Excel, and not to the even digit.
    places = decimals_of(form)
    if places is not None:
        exact = exact.quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP)
    written = f"{abs(exact):,f}"
    if places is None and "." in written:
        written = written.rstrip("0").rstrip(".")
    minus = "-" if exact < 0 else ""
    if form.type == "percent":
        return f"{minus}{written}%"
    if form.type == "money" and sign and form.currency:
        # A word such as "kr" stands behind the amount, a sign such as $ before it.
        if form.currency[0].isalpha():
            return f"{minus}{written} {form.currency}"
        return f"{minus}{form.currency}{written}"
    return f"{minus}{written}"


def decimals_of(form: CellForm) -> int | None:
    """Give how many decimals to write, or None for as many as there are."""
    if form.decimals is not None:
        return form.decimals
    return 2 if form.type == "money" else None


def _day(value: str, this_year: int) -> str:
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return value
    written = f"{_MONTHS[day.month - 1]} {day.day}"
    return written if day.year == this_year else f"{written}, {day.year}"


def number_format(form: CellForm, sign: bool, with_year: bool) -> str:
    """Give Excel's own number format that shows what `shown` writes."""
    places = decimals_of(form)
    if form.type == "date":
        return "mmmm d, yyyy" if with_year else "mmmm d"
    if form.type not in ("number", "money", "percent"):
        return "General"
    digits = "#,##0" + ("." + "0" * places if places else "")
    if places is None:
        # Excel has no format for "as many as there are" with a comma between
        # the thousands that doesn't also end a whole number with a point.
        digits = "General" if form.type != "percent" else "0.##"
    if form.type == "percent":
        return f"{digits}%"
    if form.type == "money" and sign and form.currency:
        quoted = f'"{form.currency}"'
        if form.currency[0].isalpha():
            return f'{digits}" {form.currency}"'
        return f"{quoted}{digits};-{quoted}{digits}"
    return digits


def has_other_years(days: Iterable[WorkedOut], this_year: int) -> bool:
    """Say whether any of these days is in another year than this one."""
    return any(isinstance(day, str) and day[:4] != str(this_year) for day in days)
