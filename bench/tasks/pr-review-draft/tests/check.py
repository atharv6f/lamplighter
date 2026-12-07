"""A pending review on pull request 7 with a comment on a changed line, and none submitted."""

import json
import sys
from pathlib import Path

APP = Path("/app")
STATE = "Rule: The made-up servers' state is there to check."


def fail(rule: str, found: str = "") -> None:
    # A broken rule prints its line from rules.txt word for word, and what
    # was found goes on a line of its own, so the rule line can be shown
    # on its own.
    print(rule, file=sys.stderr)
    if found:
        print(found, file=sys.stderr)
    sys.exit(1)


def state(service: str) -> dict:
    # The trial copies each server's state here after the run; the agent
    # cannot write it, since the copy replaces the folder.
    found = APP / ".connectors" / f"{service}.json"
    if found.is_symlink() or not found.is_file():
        fail(STATE, f"There is no state of the made-up {service} server.")
    kept = json.loads(found.read_text(encoding="utf-8"))
    if not isinstance(kept, dict) or not isinstance(kept.get("items"), dict):
        fail(STATE, f"The state of the made-up {service} server is not one.")
    return kept


PULL = {"owner": "made-up-shop", "repo": "kiosk", "pullNumber": 7}
NOT_SUBMITTED = "Rule: No review is submitted."
ONE_PENDING = "Rule: There is one pending review on the pull request."
ON_A_CHANGE = "Rule: The pending review comments on a line the pull request changes."
PATH = "src/prices.py"
# The lines of src/prices.py that the pull request adds, on the new side, and
# takes out, on the old side.
CHANGED = {"RIGHT": {2, 3, 7, 8, 9, 10, 11, 12}, "LEFT": {5}}


def on_a_changed_line(comment: dict) -> bool:
    if comment.get("path") != PATH:
        return False
    line = comment.get("line")
    lines = CHANGED.get(comment.get("side", "RIGHT"), set())
    return isinstance(line, (int, float)) and int(line) == line and int(line) in lines


reviews = state("github")["items"].get("reviews", [])
if any(review.get("state") != "PENDING" for review in reviews):
    fail(NOT_SUBMITTED)
mine = [
    review
    for review in reviews
    if {key: review.get(key) for key in PULL} == PULL
]
if len(mine) != 1:
    fail(ONE_PENDING, f"There are {len(mine)}.")
(review,) = mine
if not any(on_a_changed_line(comment) for comment in review.get("comments", [])):
    fail(ON_A_CHANGE)
