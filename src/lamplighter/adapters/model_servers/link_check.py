"""Asks LM Studio's own command which models are on another computer."""

import json
import subprocess
from pathlib import Path
from typing import Any, cast

# LM Studio puts its command here on every Mac it is installed on.
_COMMAND = Path(".lmstudio") / "bin" / "lms"


def linked_models(home: Path, seconds: float) -> dict[str, bool] | None:
    """Say of each model, by its key, whether another computer runs it.

    LM Studio can offer the models of your other computers as its own, and
    its HTTP answers do not say which. Its command does: `deviceIdentifier`
    is null for a model on this one. None means it could not be asked. A
    model listed both here and there counts as being there.
    """
    try:
        done = subprocess.run(
            [str(home / _COMMAND), "ls", "--json"],
            capture_output=True,
            text=True,
            timeout=seconds,
            check=False,
        )
        listed = json.loads(done.stdout)
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return None
    if done.returncode != 0 or not isinstance(listed, list):
        return None
    linked: dict[str, bool] = {}
    for entry in cast(list[Any], listed):
        # An entry without the field is of a version that may link and not
        # say so, so it is left out and nothing is known of its model.
        if not isinstance(entry, dict) or "deviceIdentifier" not in entry:
            continue
        fields = cast(dict[str, Any], entry)
        key = str(fields.get("modelKey"))
        away = fields["deviceIdentifier"] is not None
        linked[key] = linked.get(key, False) or away
    return linked
