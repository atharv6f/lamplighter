"""Reading the recorder's records of one run, which the tests could have written.

The records lie in the run's scratch, where the tests may write too, so
each is read as a wall's file: a link, a pipe or a huge file is passed
over. Only the keys of the changed files are read, and only lists of line
numbers are taken from them. A false record can change which lines show
as run, which is evidence, and never the verdict's outcome.
"""

import json
import os
import re
from collections.abc import Sequence
from typing import cast

from lamplighter.adapters.wall_files import Unread, read_regular
from lamplighter.ports import LinesSeen

# The most records read, the most bytes of each, and of all. A record is
# a few kilobytes for each changed file, so the caps only stop tests that
# would have the harness read and parse gigabytes.
MOST_RECORDS = 1_000
MOST_RECORD_BYTES = 16 * 1024 * 1024
MOST_TOTAL_BYTES = 64 * 1024 * 1024
# The names the recorder gives: its process id, then a number.
_RECORD_NAME = re.compile(r"lines-[0-9]+-[0-9]+\.json")


def lines_seen(out: str, wanted: Sequence[str]) -> tuple[LinesSeen, ...]:
    """Merge the records in `out` for the `wanted` paths: a line ran when any ran it.

    A path no record names is left out. A record that cannot be read, is
    over what is left of the caps, or is not the recorder's shape, is
    passed over.
    """
    lines: dict[str, set[int]] = {}
    ran: dict[str, set[int]] = {}
    total = 0
    for name in _record_names(out)[:MOST_RECORDS]:
        cap = min(MOST_RECORD_BYTES, MOST_TOTAL_BYTES - total)
        data = read_regular(out, name, cap)
        if isinstance(data, Unread):
            continue
        total += len(data)
        for path, (found_lines, found_ran) in _entries(data, wanted).items():
            lines.setdefault(path, set()).update(found_lines)
            ran.setdefault(path, set()).update(found_ran)
    return tuple(
        LinesSeen(path, tuple(sorted(lines[path])), tuple(sorted(ran[path])))
        for path in sorted(lines)
    )


def _record_names(out: str) -> list[str]:
    # The tests may have removed the folder, which then holds no record.
    # A link they put in its place is listed, but each read opens the
    # folder without following a link, so nothing of yours is read.
    try:
        names = os.listdir(out)
    except OSError:
        return []
    return sorted(name for name in names if _RECORD_NAME.fullmatch(name))


def _entries(
    data: bytes, wanted: Sequence[str]
) -> dict[str, tuple[list[int], list[int]]]:
    """Give each wanted path's two lists of line numbers, from one record."""
    try:
        record: object = json.loads(data)
    # A record the tests cut short, or wrote themselves, is not one.
    except (ValueError, RecursionError):
        return {}
    if not isinstance(record, dict):
        return {}
    # JSON's objects have text keys, so only the values are unknown.
    paths = cast(dict[str, object], record)
    found: dict[str, tuple[list[int], list[int]]] = {}
    for path in wanted:
        entry = paths.get(path)
        if not isinstance(entry, dict):
            continue
        seen = cast(dict[str, object], entry)
        lines, ran = _numbers(seen.get("lines")), _numbers(seen.get("ran"))
        if lines is not None and ran is not None:
            found[path] = (lines, ran)
    return found


def _numbers(value: object) -> list[int] | None:
    """Give the value as line numbers, or None when it is not a list of them."""
    if not isinstance(value, list):
        return None
    numbers: list[int] = []
    for item in cast(list[object], value):
        # A bool is an int to Python, and never a line number.
        if type(item) is not int or item < 1:
            return None
        numbers.append(item)
    return numbers
