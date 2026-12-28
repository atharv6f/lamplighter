"""Finds the numbers in a written text that nothing the model was given explains. Pure.

A number a model gets wrong looks as sure as a right one, and code can look
for it where the model can't: in the user's words and in the results of the
run. A number may also be a sum, a difference or a share of two that are
there, or the sum of several in a row, since a document is asked for such
things.
"""

import re
from collections.abc import Iterable, Sequence
from itertools import accumulate, product

# A time of day, or else a number. Text from outside may hold anything that
# only looks like a time.
_NUMBER = re.compile(r"(?<!\d)(?:[01]?\d|2[0-3]):[0-5]\d(?!\d)|\d+(?:\.\d+)?")
# A name such as the box `b11` of a diagram says no number.
_NAME = re.compile(r"\b[a-z]+\d+\b")
# "1,200" and "1 200" are one number, with any of the spaces used for that.
_THOUSANDS = re.compile(r"(?<=\d)[,\u202f\u2009\u00a0 ](?=\d{3}\b)")
# Small ones count things on the page, such as two people or three steps.
_SMALL = 10
# With more, two of them explain nearly every number, so pairs say nothing.
_MOST_PAIRED = 120
# A longer line is no list that anybody adds up by eye.
_MOST_IN_A_ROW = 60


def not_given(text: str, given: Iterable[str]) -> tuple[str, ...]:
    """Give the numbers in `text` that `given` doesn't hold or explain, in order."""
    lines = [_numbers(line) for each in given for line in each.splitlines()]
    known = {number for line in lines for number in line}
    asked = [
        number
        for number in dict.fromkeys(_numbers(_NAME.sub("", text)))
        if number not in known and not _is_small(number)
    ]
    if not asked:
        return ()
    explained = _from_two(known) | _between_clocks(known) | _sums_in_a_row(lines)
    # "7 PM" is written as 7:00 too.
    explained |= {f"{number}:00" for number in known}
    return tuple(number for number in asked if number not in explained)


def _numbers(text: str) -> list[str]:
    return [_plain(each) for each in _NUMBER.findall(_THOUSANDS.sub("", text))]


def _plain(number: str) -> str:
    """Write 46.50 and 46.5 the same, and leave a time of day as it is."""
    return number if ":" in number else f"{float(number):.10g}"


def _is_small(number: str) -> bool:
    return number.isdigit() and int(number) <= _SMALL


def _from_two(known: Iterable[str]) -> set[str]:
    values = {float(number) for number in known if ":" not in number}
    if len(values) > _MOST_PAIRED:
        return set()
    found: set[str] = set()
    for one, other in product(values, repeat=2):
        found |= {f"{one + other:.10g}", f"{abs(one - other):.10g}"}
        if other:
            shares = (100 * one / other, 100 * abs(one - other) / other)
            found |= {
                f"{float(f'{share:.{n}f}'):.10g}" for share in shares for n in (0, 1)
            }
    return found


def _sums_in_a_row(lines: Iterable[Sequence[str]]) -> set[str]:
    """Give the sums of three or more numbers in a row, as of a list with a total.

    A list such as "week 1 22, week 2 35" has a number to each name, so every
    other one is added up as well.
    """
    found: set[str] = set()
    for line in lines:
        values = [float(number) for number in line if ":" not in number]
        for row in (values, values[::2], values[1::2]):
            for first in range(len(row) if len(row) <= _MOST_IN_A_ROW else 0):
                sums = list(accumulate(row[first:]))
                found |= {f"{total:.10g}" for total in sums[2:]}
    return found


def _between_clocks(known: Iterable[str]) -> set[str]:
    """Give the time from each hour of the day to each other, as it may be written."""
    clocks = {_minutes(number) for number in known if ":" in number}
    if len(clocks) > _MOST_PAIRED:
        return set()
    found: set[str] = set()
    for one, other in product(clocks, repeat=2):
        hours, minutes = divmod(abs(one - other), 60)
        found |= {str(hours * 60 + minutes), f"{hours}:{minutes:02}", str(minutes)}
    return found


def _minutes(clock: str) -> int:
    hours, minutes = clock.split(":")
    return int(hours) * 60 + int(minutes)
