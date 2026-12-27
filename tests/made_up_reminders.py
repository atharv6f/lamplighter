"""A program that stands in for `open` and Lamplighter's app for Reminders.

It keeps its reminders in a file of the test, so no test reaches the lists of
the Mac it runs on.
"""

import json
import sys
from pathlib import Path
from typing import cast

from lamplighter.adapters import AppleReminders
from lamplighter.ports import Clock, JsonObject

HELPER = Path("/nowhere/Lamplighter Reminders.app")

_PROGRAM = """
import json, sys
from pathlib import Path

lists = Path(sys.argv[1])
stdin, request, stdout, answer, helper = sys.argv[3:]
assert (stdin, stdout, helper) == ("--stdin", "--stdout", sys.argv[2])
asked = json.loads(Path(request).read_text())
assert asked["v"] == 1 and Path(asked["folder"]).is_dir()
state = json.loads(lists.read_text())
state["asked"].append(asked)
held, key = state["held"], asked["key"]
if state["says"] is not None:
    said = state["says"]
elif asked["do"] == "add":
    if asked["stays_here"] and not state["list_here"]:
        said = json.dumps({"answer": "no_list_here"})
    else:
        held.setdefault(key, asked)
        said = json.dumps({"answer": "added"})
elif asked["do"] == "find":
    said = json.dumps({"answer": "here" if key in held else "not_here"})
else:
    said = json.dumps({"answer": "removed" if held.pop(key, None) else "not_here"})
lists.write_text(json.dumps(state))
Path(answer).write_text(said)
sys.exit(state["code"])
"""


class MadeUpLists:
    """The lists of the stand-in: what it holds, was asked, and is to say."""

    def __init__(self, folder: Path) -> None:
        self._file = folder / "lists.json"
        self._save(
            {"held": {}, "asked": [], "says": None, "list_here": True, "code": 0}
        )

    def _save(self, state: dict[str, object]) -> None:
        self._file.write_text(json.dumps(state))

    def set(self, **fields: object) -> None:
        self._save({**self.state(), **fields})

    def state(self) -> dict[str, object]:
        return json.loads(self._file.read_text())

    def asked(self) -> list[JsonObject]:
        return cast(list[JsonObject], self.state()["asked"])

    def held(self) -> list[str]:
        return list(cast(dict[str, object], self.state()["held"]))

    def reminders(self, clock: Clock) -> AppleReminders:
        return AppleReminders(
            HELPER,
            clock,
            (sys.executable, "-c", _PROGRAM, str(self._file), str(HELPER)),
        )
