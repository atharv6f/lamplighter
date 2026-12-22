"""The `[loop]` table of the settings file: what the loop may use, and the wait."""

import dataclasses
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from lamplighter.adapters import TomlPlain, with_table
from lamplighter.ports import Failure, from_stored
from lamplighter.ports.json_value import JsonValue

# A dollar in the micro-dollars every cost is kept in.
MICRO_DOLLARS = 1_000_000


@dataclass(frozen=True, slots=True)
class LoopSettings:
    """The loop's limits in one UTC month, each 1 or more, and how trials run.

    `month_dollars` is the most its bench runs and proposer calls may cost,
    and `held_out_uses_per_month` the most held-out experiments it starts.
    `machine_hours` is the most hours its experiments may run, with no
    limit when None. `wait` lets the rollout's wait put a candidate in use
    when you say nothing; while it is off, a candidate only waits for you.
    """

    month_dollars: int
    held_out_uses_per_month: int
    machine_hours: int | None = None
    wait: bool = False


# The keys the table must name. The rest are off, or have no limit, when left out.
_NEEDED = ("month_dollars", "held_out_uses_per_month")
_KEYS = frozenset(field.name for field in dataclasses.fields(LoopSettings))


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
        settings = loop_settings_of(table)
    except (OSError, tomllib.TOMLDecodeError, ValueError) as error:
        return f"{path}: the [loop] table cannot be read: {error}."
    for name in ("month_dollars", "held_out_uses_per_month", "machine_hours"):
        if getattr(settings, name) is not None and getattr(settings, name) < 1:
            return f"{path}: loop.{name} must be 1 or more."
    return settings


def wait_is_on(path: Path | None) -> bool:
    """Say whether the settings file at `path` switches the rollout's wait on now.

    With no file, or a `[loop]` table that does not read, it is off, so
    nothing goes in use without your yes.
    """
    if path is None:
        return False
    found = read_loop_settings(path)
    return isinstance(found, LoopSettings) and found.wait


def loop_settings_of(table: object) -> LoopSettings:
    """Read the `[loop]` table as the file gives it, before its limits are checked.

    Raises ValueError for a key it does not know, a needed key left out,
    or a value of the wrong type, so a key spelled wrong never goes
    unseen as a switch left off.
    """
    if not isinstance(table, dict):
        raise ValueError("it is not a table")
    plain = cast(dict[str, JsonValue], table)
    keys = set(plain)
    unknown = sorted(keys - _KEYS)
    if unknown:
        raise ValueError(f"it has keys it does not know: {', '.join(unknown)}")
    missing = [key for key in _NEEDED if key not in keys]
    if missing:
        raise ValueError(f"it needs {', '.join(missing)}")
    return from_stored(LoopSettings, plain)


def with_loop_settings(text: str, settings: LoopSettings) -> str | Failure:
    """Give the settings text with its `[loop]` table set to `settings`.

    Every other byte is kept. A key at its default is written only when
    the table names it already, so switching something off leaves no new
    line behind, and a limit of None takes `machine_hours` out.
    """
    try:
        table: object = tomllib.loads(text).get("loop", {})
    except tomllib.TOMLDecodeError as error:
        return Failure(
            kind="invalid_input",
            effect="none",
            message=f"The settings file is not TOML that can be read: {error}.",
            source="loop_settings",
        )
    named: set[str] = (
        set(cast(dict[str, object], table)) if isinstance(table, dict) else set()
    )
    value: dict[str, TomlPlain] = {}
    for field in dataclasses.fields(LoopSettings):
        now = getattr(settings, field.name)
        if now is not None and (field.name in named or now != field.default):
            value[field.name] = now
    return with_table(text, ("loop",), value)
