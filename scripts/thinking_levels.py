"""Writes how hard each model can be told to think, as OpenRouter lists it.

Run it from the repo's root with `uv run python -m scripts.thinking_levels FILE`.
FILE is a copy of https://openrouter.ai/api/v1/models, which anyone may read.
The result is `src/lamplighter/app/thinking_levels.json`, which the service
reads. It holds a model's levels from the least to the most, then the one its
maker uses when nothing is asked.

A model is left out when nothing could be chosen for it:
- it does not think, or always does and has no levels;
- it is not said whether it thinks by itself.
"""

import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

from lamplighter.ports import Effort, EffortRange, as_effort, in_order

LEVELS = Path("src/lamplighter/app/thinking_levels.json")
# What a model that can only think or not think is told, for either.
_ON_OR_OFF = EffortRange(("none", "high"), "high")

type Table = Mapping[str, Any]


def main() -> int:
    """Write the levels from the file named, and say how many models have some."""
    if len(sys.argv) != 2:
        print("usage: python -m scripts.thinking_levels FILE", file=sys.stderr)
        return 2
    listed = cast(Table, json.loads(Path(sys.argv[1]).read_text("utf-8")))
    found = levels_by_model(cast(list[Table], listed["data"]))
    LEVELS.write_text(levels_text(found), "utf-8")
    print(f"{len(found)} models")
    return 0


def levels_by_model(models: list[Table]) -> dict[str, EffortRange]:
    """Give the levels of each model that has a choice, by its id."""
    found: dict[str, EffortRange] = {}
    for model in models:
        # A colon starts another way to run the same model, such as `:batch`.
        thinks = cast(Table | None, model.get("reasoning"))
        if thinks is not None and ":" not in model["id"]:
            levels = _levels(thinks)
            if len(levels.efforts) > 1:
                found[model["id"]] = levels
    return dict(sorted(found.items()))


def _levels(thinks: Table) -> EffortRange:
    given = map(as_effort, thinks.get("supported_efforts") or ())
    efforts = in_order([effort for effort in given if effort is not None])
    by_itself = thinks.get("default_enabled")
    if not efforts:
        can_stop = by_itself is True and not thinks.get("mandatory")
        return _ON_OR_OFF if can_stop else EffortRange()
    # One that thinks only when asked uses none of the levels until then.
    said = thinks.get("default_effort")
    usual = "none" if by_itself is False and "none" in efforts else as_effort(said)
    return EffortRange(efforts, usual)


def levels_text(found: Mapping[str, EffortRange]) -> str:
    """Give the file's text, with one model on each line."""
    lines = [f" {json.dumps(name)}: {_row(found[name])}" for name in found]
    return "{\n" + ",\n".join(lines) + "\n}\n"


def _row(levels: EffortRange) -> str:
    row: list[list[Effort] | Effort | None] = [list(levels.efforts), levels.usual]
    return json.dumps(row)


if __name__ == "__main__":
    sys.exit(main())
