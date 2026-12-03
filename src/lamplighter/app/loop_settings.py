"""The `[loop]` table of the settings file: what the loop may use in a month."""

import tomllib
from dataclasses import dataclass
from pathlib import Path

from lamplighter.ports import from_plain

# A dollar in the micro-dollars every cost is kept in.
MICRO_DOLLARS = 1_000_000


@dataclass(frozen=True, slots=True)
class LoopSettings:
    """The loop's limits in one UTC month, each 1 or more.

    `month_dollars` is the most its bench runs and proposer calls may cost,
    and `held_out_uses_per_month` the most held-out experiments it starts.
    """

    month_dollars: int
    held_out_uses_per_month: int


def read_loop_settings(path: Path) -> LoopSettings | str:
    """Read the `[loop]` table of the settings file at `path`, or say what is wrong.

    The table has no defaults: with none, nothing would bound what the
    loop spends.
    """
    try:
        with path.open("rb") as file:
            table = tomllib.load(file).get("loop")
        if table is None:
            return (
                f"{path} has no [loop] table, which says what the loop may"
                " spend in a month. Add it as lamplighter.toml in the checkout has it."
            )
        settings = from_plain(LoopSettings, table)
    except (OSError, tomllib.TOMLDecodeError, ValueError) as error:
        return f"{path}: the [loop] table cannot be read: {error}."
    for name in ("month_dollars", "held_out_uses_per_month"):
        if getattr(settings, name) < 1:
            return f"{path}: loop.{name} must be 1 or more."
    return settings
