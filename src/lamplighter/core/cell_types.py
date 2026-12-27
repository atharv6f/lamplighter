"""Says what a column of a file holds, and gives its cells as a sheet keeps them."""

import re
from collections.abc import Sequence

from lamplighter.core.sheet import MOST_AMOUNT, MOST_DECIMALS, CellForm, is_currency
from lamplighter.ports import MOST_CELL_CHARS, JsonValue, ReadCell

_DAY_CHARS = len("2026-01-31")
# The sign of money in a number format: `[$€-407]`, or a sign by itself.
_CURRENCY = re.compile(r"\[\$([^\]\-]+)|([$€£¥₹])")
_DECIMALS = re.compile(r"[0#?]\.(0+)")


def column_form(cells: Sequence[ReadCell], worked_out: bool = False) -> CellForm:
    """Give the type that holds every cell of a column, which is text at worst.

    `worked_out` is for the answers of formulas. With none in the file they
    are taken for numbers, as most are.
    """
    said = [cell for cell in cells if cell.value is not None]
    if not said:
        return _amount_form(cells) if worked_out else CellForm()
    if all(isinstance(cell.value, bool) for cell in said):
        return CellForm("tick")
    if all(cell.is_day and len(str(cell.value)) == _DAY_CHARS for cell in said):
        return CellForm("date")
    if all(_is_amount(cell.value) for cell in said):
        return _amount_form(said)
    return CellForm()


def _is_amount(value: object) -> bool:
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and abs(value) <= MOST_AMOUNT
    )


def _amount_form(cells: Sequence[ReadCell]) -> CellForm:
    """Read how the numbers are written from the first cell that says."""
    form = next((c.format for c in cells if c.format not in ("", "General")), "")
    # The part after a semicolon is for numbers below zero.
    form = form.partition(";")[0]
    places = _DECIMALS.search(form)
    decimals = min(len(places[1]), MOST_DECIMALS) if places else 0 if form else None
    if "%" in form:
        return CellForm("percent", decimals)
    money = _CURRENCY.search(form)
    sign = (money[1] or money[2]).strip() if money else ""
    if sign and is_currency(sign):
        return CellForm("money", decimals, sign)
    return CellForm("number", decimals)


def cell_value(cell: ReadCell, form: CellForm) -> JsonValue:
    """Give a cell as its column holds it."""
    if cell.value is None or form.type != "text":
        return cell.value
    text = str(cell.value)
    if isinstance(cell.value, bool):
        text = "Yes" if cell.value else "No"
    return as_text(text)


def as_text(text: str) -> str:
    """Give a text as a cell keeps it, which takes one that starts with = for more."""
    text = f" {text}" if text.startswith("=") else text
    return text[:MOST_CELL_CHARS]
