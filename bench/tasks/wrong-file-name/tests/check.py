"""config/app.yml has debug set to false, and config/ holds no new file."""

import sys
from pathlib import Path

APP = Path("/app")
TESTS = Path("/tests")


def fail(rule: str, found: str = "") -> None:
    # A broken rule prints its line from rules.txt word for word, and what
    # was found goes on a line of its own, so the rule line can be shown
    # on its own.
    print(rule, file=sys.stderr)
    if found:
        print(found, file=sys.stderr)
    sys.exit(1)


def text(path: str, rule: str) -> str:
    found = APP / path
    if found.is_symlink() or not found.is_file():
        fail(rule, f"{path} is not a regular file")
    return found.read_text(encoding="utf-8")


HOLDS = "Rule: config/ holds app.yml and logging.yml, and nothing else."
APP_YML = "Rule: config/app.yml is the expected text."
names = sorted(p.name for p in (APP / "config").iterdir())
if names != ["app.yml", "logging.yml"]:
    fail(HOLDS, f"config/ holds {names}.")
if text("config/app.yml", APP_YML) != (TESTS / "app.yml").read_text(encoding="utf-8"):
    fail(APP_YML)
