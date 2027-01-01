"""Collects what is wrong in a text that a model wrote for a sheet."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from lamplighter.ports import JsonObject, JsonValue

_MOST_PROBLEMS = 12


class Unfit(Exception):
    """Ends the reading of a text that is no sheet. It never leaves this package."""


@dataclass
class Problems:
    """What is wrong in a text, in sentences for the model that wrote it."""

    found: list[str] = field(default_factory=list[str])

    def add(self, problem: str) -> None:
        """Note one problem."""
        self.found.append(problem)

    def told(self) -> tuple[str, ...]:
        """Give the first ones, and how many are left out."""
        left = len(self.found) - _MOST_PROBLEMS
        more = (f"{left} more problems of this kind.",) if left > 0 else ()
        return (*self.found[:_MOST_PROBLEMS], *more)


def as_object(value: JsonValue, what: str) -> JsonObject:
    """Give the value as an object, or end the reading."""
    if not isinstance(value, Mapping):
        raise Unfit(f"{what} is written as an object, in {{ }}.")
    return value


def as_list(value: JsonValue, what: str) -> Sequence[JsonValue]:
    """Give the value as a list, or end the reading."""
    if not isinstance(value, list | tuple):
        raise Unfit(f"{what} is written as a list, in [ ].")
    return value
