"""Gives the tabs of an Excel file names that Excel takes, each only once."""

import re
from collections.abc import Iterable, Iterator

_NOT_IN_A_NAME = re.compile(r"[\[\]:*?/\\\x00-\x1f]")
_LONGEST = 31


def excel_tab_names(names: Iterable[str]) -> Iterator[str]:
    """Give each name as Excel takes it, with a number behind one that is used.

    A name it gave before stays as it is.
    """
    used: set[str] = set()
    for each in names:
        # Excel takes no quote at either end.
        plain = _NOT_IN_A_NAME.sub(" ", each).strip().strip("'").strip()
        name = plain[:_LONGEST].rstrip(" '") or "Sheet"
        count = 1
        # Excel keeps "History" for itself.
        while name.casefold() in used or name.casefold() == "history":
            count += 1
            behind = f" {count}"
            name = (plain or "Sheet")[: _LONGEST - len(behind)] + behind
        used.add(name.casefold())
        yield name
