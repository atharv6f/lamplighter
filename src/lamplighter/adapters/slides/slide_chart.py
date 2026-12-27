"""A chart's numbers, read from the short text a model writes them in."""

import math
import re
from dataclasses import dataclass

from lamplighter.ports import ChartKind

_THOUSANDS = re.compile(r",\s*\d{1,3}$")
MOST_POINTS = 40


@dataclass(frozen=True, slots=True)
class Chart:
    """What a chart shows: a number for each name."""

    kind: ChartKind
    names: tuple[str, ...]
    values: tuple[float, ...]


def chart_of(kind: str, data: str) -> tuple[Chart | None, str]:
    """Read `Aug,1200;Sep,1900`. Gives the chart, or None and what is wrong."""
    if kind != "bar" and kind != "line":
        return None, 'A chart needs type="bar" or type="line".'
    names: list[str] = []
    values: list[float] = []
    for point in filter(None, (each.strip() for each in data.split(";"))):
        name, comma, number = point.rpartition(",")
        value = _number(number)
        if not comma or not name.strip() or value is None:
            return None, (
                f'The chart has "{point[:40]}" where it needs a name and a '
                "number, as in Aug,1200;Sep,1900."
            )
        # "Aug,1,200" would read as the number 200 under the name "Aug,1".
        if _THOUSANDS.search(name) and len(number.strip()) == 3:
            return None, f'Write the number in "{point[:40]}" without a comma in it.'
        names.append(name.strip())
        values.append(value)
    if len(names) < 2:
        return None, "A chart needs at least two names with a number each."
    if len(names) > MOST_POINTS:
        return None, f"A chart can show at most {MOST_POINTS} numbers."
    return Chart(kind, tuple(names), tuple(values)), ""


def _number(text: str) -> float | None:
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None
