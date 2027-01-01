"""How much a yes takes for an act whose level the service decides.

The handler does not decide. It gives the differences the act would make,
each a field's name with its value before and after. This module looks each
name up in the act's row and classes the difference by the row's rule. So
the rule for a field is written once, in its row, and a handler cannot call
a change that adds power a press.

Three rules hold for every row, and for rows not yet written:
- An act whose level the service decides has a row. A test walks the
  contract's calls and fails for a built one without.
- A difference whose field the row does not name is strong.
- A rule takes the difference and the facts the handler read, and reads no
  file and no setting. Your setting for authentication is applied after it, to
  every act alike.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_records import ConfirmLevel, MarkedText


@dataclass(frozen=True, slots=True)
class Difference:
    """One field an act would change, with its value before and after."""

    field: str
    before: JsonValue
    after: JsonValue


# A field's rule: the level a change of it asks for. `none` is done at once,
# `press` asks for a press challenge, `strong` for the stronger one. The
# facts are what the handler read that the rule needs, such as whether a
# session has read outside text.
type FieldRule = Callable[[Difference, JsonObject], ConfirmLevel]

# One act's row: a rule for each field it may change.
type LevelRow = Mapping[str, FieldRule]

_ORDER: tuple[ConfirmLevel, ...] = ("none", "press", "strong")


@dataclass(frozen=True, slots=True)
class Level:
    """The level an act's differences ask for, and the lines the module adds.

    `lines` say which fields changed that the row has no rule for; the
    handler's own lines say the rest.
    """

    level: ConfirmLevel
    lines: tuple[MarkedText, ...]


def level_of(
    row: LevelRow, differences: tuple[Difference, ...], facts: JsonObject
) -> Level:
    """Give the strongest level any difference asks for; with none, `none`."""
    level: ConfirmLevel = "none"
    lines: list[MarkedText] = []
    for difference in differences:
        rule = row.get(difference.field)
        if rule is None:
            found: ConfirmLevel = "strong"
            lines.append(_unknown_field(difference.field))
        else:
            found = rule(difference, facts)
        if _ORDER.index(found) > _ORDER.index(level):
            level = found
    return Level(level, tuple(lines))


def _unknown_field(field: str) -> MarkedText:
    # The value is not shown: it may be words a model or the owner wrote,
    # which a harness line must not carry as its own.
    return MarkedText(text=f"{field} changes.", source="harness", unseen=(), cut=False)
