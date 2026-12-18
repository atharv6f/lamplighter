"""The one line of JSON a command prints for the app, shaped as a refusal on the link.

The app runs a few commands on this Mac and reads what they print as data,
never as sentences. Each prints one JSON object on standard output: `ok`
true with the command's own fields, or `ok` false with a `reason` and a
`message`, as a refusal on the link gives them. The command's words for a
person go to standard error, for the log, and its exit status is 0 only
when `ok` is true.
"""

import json
from collections.abc import Sequence

from lamplighter.ports.json_value import JsonObject


def worked(fields: JsonObject) -> str:
    """Give the line of a command that worked, with its own fields."""
    return _line({"ok": True, **fields})


def failed(reason: str, message: str) -> str:
    """Give the line of a command that failed: why, as a fixed reason and in words."""
    return _line({"ok": False, "reason": reason, "message": message})


def step_line(ended: int, refusals: Sequence[tuple[str, str]]) -> str:
    """Give the line of a step by its exit status, and the first refusal it said.

    A step that failed said why before it ended, so its first refusal is
    the one that stopped it.
    """
    if ended == 0:
        return worked({})
    assert refusals, "a step that failed said why"
    reason, message = refusals[0]
    return failed(reason, message)


def _line(value: JsonObject) -> str:
    # One line, so the app reads the first line whole. Text is kept as it
    # is, not escaped to ASCII, so a message reads as it was written.
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n"
