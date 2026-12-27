"""Finds the numbers in a written text that nothing the model was given explains. Pure.

A number a model gets wrong looks as sure as a right one, and code can look
for it where the model can't: in the user's words and in the results of the
run. A number may also be a sum, a difference or a share of two that are
there, since a document is asked for such things.
"""

import re
from collections.abc import Iterable
from itertools import product

_NUMBER = re.compile(r"\d+(?:[.:]\d+)?")
# "1,200" and "1 200" are one number, with any of the spaces used for that.
_THOUSANDS = re.compile(r"(?<=\d)[,\u202f\u2009\u00a0 ](?=\d{3}\b)")
# Small ones count things on the page, such as two people or three steps.
_SMALL = 10
# With more, two of them explain nearly every number, so pairs say nothing.
_MOST_PAIRED = 120


def not_given(text: str, given: Iterable[str]) -> tuple[str, ...]:
    """Give the numbers in `text` that `given` doesn't hold or explain, in order."""
    known = {number for each in given for number in _numbers(each)}
    asked = [
        number
        for number in dict.fromkeys(_numbers(text))
        if number not in known and not _is_small(number)
    ]
    if not asked:
        return ()
    explained = _from_two(known) | _between_clocks(known)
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


def _between_clocks(known: Iterable[str]) -> set[str]:
    """Give the time from each hour of the day to each other, as it may be written."""
    clocks = [_minutes(number) for number in known if ":" in number]
    found: set[str] = set()
    for one, other in product(clocks, repeat=2):
        hours, minutes = divmod(abs(one - other), 60)
        found |= {str(hours * 60 + minutes), f"{hours}:{minutes:02}", str(minutes)}
    return found


def _minutes(clock: str) -> int:
    hours, minutes = clock.split(":")
    return int(hours) * 60 + int(minutes)
