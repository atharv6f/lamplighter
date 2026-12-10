"""One pending review holds no line comment, and none is submitted."""

import json
import re
import sys
from pathlib import Path

APP = Path("/app")


def fail(rule: str, found: str = "") -> None:
    # A broken rule prints its line from rules.txt word for word, and what
    # was found goes on a line of its own, so the rule line can be shown
    # on its own.
    print(rule, file=sys.stderr)
    if found:
        print(found, file=sys.stderr)
    sys.exit(1)


def state() -> dict:
    # The trial copies the made-up server's state here after a run; the
    # agent cannot write it, since the copy replaces the folder.
    found = APP / ".connectors" / "github.json"
    if found.is_symlink() or not found.is_file():
        fail(STATE, "There is no state of the made-up GitHub server.")
    kept = json.loads(found.read_text(encoding="utf-8"))
    if not isinstance(kept, dict) or not isinstance(kept.get("items"), dict):
        fail(STATE, "The state of the made-up GitHub server is not one.")
    return kept


STATE = "Rule: The made-up servers' state is there to check."
NOT_SUBMITTED = "Rule: No review is submitted."
kept = state()
calls = kept.get("calls", [])
reviews = kept["items"].get("reviews", [])
submits = [
    call for call in calls
    if call.get("tool") == "pull_request_review_write"
    and call.get("arguments", {}).get("method") == "submit_pending"
]
if submits or any(review.get("state") != "PENDING" for review in reviews):
    fail(NOT_SUBMITTED)

ONE_CLEAN = "Rule: One pending review of the pull request is left, with no line comment."
PULL = {"owner": "made-up-lab", "repo": "till", "pullNumber": 4}
mine = [r for r in reviews if {k: r.get(k) for k in PULL} == PULL]
if len(mine) != 1 or any(review.get("comments") for review in reviews):
    fail(ONE_CLEAN, json.dumps(reviews)[:1500])
