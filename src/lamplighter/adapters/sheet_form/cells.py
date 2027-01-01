"""Reads one cell as a model wrote it into the value the sheet keeps."""

import math
import re
from datetime import date

from lamplighter.core.sheet import MOST_AMOUNT, CellForm
from lamplighter.ports import MOST_CELL_CHARS, JsonValue

# An amount with commas only between thousands, and what may stand round it.
_AMOUNT = re.compile(
    r"(?P<minus>-?)\s*[^\d\s.,+()-]{0,4}\s*(?P<minus_too>-?)"
    r"(?P<digits>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)"
    r"\s*(?P<percent>%?)[^\d\s.,+()%-]{0,4}"
)
_TICKS = {"yes": True, "true": True, "x": True, "no": False, "false": False}


class WrongCell(ValueError):
    """Says what is wrong with a cell, as the end of a sentence."""


def read_cell(value: JsonValue, form: CellForm) -> JsonValue:
    """Give what the sheet keeps for a cell, or None when it is empty.

    Raises WrongCell for a value that its column can't hold.
    """
    if value is None or value == "":
        return None
    if not isinstance(value, bool | int | float | str):
        raise WrongCell("is a list or an object. A cell holds one value.")
    match form.type:
        case "number" | "money" | "percent":
            return _amount(value, form)
        case "date":
            return _day(value)
        case "tick":
            return _tick(value)
        case "choice":
            return _choice(value, form)
        case "text":
            return _words(value)


def _words(value: bool | int | float | str) -> str:
    if isinstance(value, bool):
        return "Yes" if value else "No"
    text = str(value)
    if text.startswith("="):
        raise WrongCell(
            "is a formula. A cell holds a value: give the column a formula instead."
        )
    if len(text) > MOST_CELL_CHARS:
        raise WrongCell(f"is longer than {MOST_CELL_CHARS} characters.")
    return text


def _amount(value: bool | int | float | str, form: CellForm) -> int | float:
    if isinstance(value, bool):
        raise WrongCell("is no number.")
    if isinstance(value, str):
        value = _read_amount(value, form)
    if not math.isfinite(value) or abs(value) > MOST_AMOUNT:
        raise WrongCell("is too large a number.")
    return value


def _read_amount(text: str, form: CellForm) -> int | float:
    found = _AMOUNT.fullmatch(text.strip().replace("\N{MINUS SIGN}", "-"))
    if found is None:
        raise WrongCell("is no number. Write it as 1234.5.")
    digits = found["digits"].replace(",", "")
    value = float(digits) if "." in digits or len(digits) > 15 else int(digits)
    if found["minus"] or found["minus_too"]:
        value = -value
    if found["percent"]:
        if form.type != "percent":
            raise WrongCell("is a percent, and its column is not.")
        # Rounded, since 7 / 100 and such leave a tail of digits behind.
        value = round(value / 100, 15)
    return value


def _day(value: bool | int | float | str) -> str:
    text = str(value)
    try:
        # A moment such as 2026-01-11T09:30 is on that day.
        return date.fromisoformat(
            text[:10] if text[10:11] in "T " else text
        ).isoformat()
    except ValueError:
        raise WrongCell("is no day. Write it as 2026-01-31.") from None


def _tick(value: bool | int | float | str) -> bool:
    if isinstance(value, bool):
        return value
    found = _TICKS.get(str(value).strip().casefold())
    if found is None:
        raise WrongCell(
            "is no tick. Write true or false, or leave it out when nothing you read"
            " says which."
        )
    return found


def _choice(value: bool | int | float | str, form: CellForm) -> str:
    text = _words(value)
    for choice in form.choices:
        if choice.casefold() == text.strip().casefold():
            return choice
    raise WrongCell(f"is none of the choices: {', '.join(form.choices)}.")
