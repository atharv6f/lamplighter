"""Check the app's lines in the Mac's log: its fixed events only, no typed marker.

The app writes to the Mac's log only through its event log: an event's
name from its code, then fields of its own words, counts and lengths of
time (`act_not_taken call=folder.add reason=no_such`). After a session the
log is read for the session's window, and every line of the app's
subsystem must be one of those events, with no text of the owner's in it.
A marker typed into a chat during the session must never be found.

On the Mac:

    /usr/bin/log show --style ndjson --start "2026-12-20 10:00:00" \\
        --predicate 'subsystem BEGINSWITH "io.github.atharv6f.lamplighter"' \\
        > app-log.ndjson
    uv run python -m scripts.trial.app_log_check app-log.ndjson --marker made-up-7f3a

It prints each problem with the line's time, never the line itself, and
exits 1 if there is one.
"""

import argparse
import json
import re
import sys
from collections.abc import Iterable
from pathlib import Path

SUBSYSTEM = "io.github.atharv6f.lamplighter"
SOURCES = Path(__file__).resolve().parents[2] / "mac" / "Sources"
# An event's name as the app's code writes it, perhaps on the next line.
_EVENT = re.compile(r'LogEvent\(\s*"([a-z_]+)"')
# A line the test kit writes whole, so the trial app's log says it holds
# made-up data.
_WHOLE_LINE = re.compile(r'StaticString = "([^"]+)"')
_FIELD = re.compile(r"[a-z_]+=[A-Za-z0-9_.:-]+")


def known_events(sources: Path) -> set[str]:
    """Give every event name the app's code can write."""
    return {
        name
        for path in sources.rglob("*.swift")
        for name in _EVENT.findall(path.read_text(encoding="utf-8"))
    }


def whole_lines(sources: Path) -> set[str]:
    """Give the lines the test kit writes whole."""
    kit = sources / "TestKit" / "TestKit.swift"
    return set(_WHOLE_LINE.findall(kit.read_text(encoding="utf-8")))


def fits(message: str, events: set[str], lines: set[str]) -> bool:
    """Say whether a line is one of the app's events, or a whole line of the kit."""
    if message in lines:
        return True
    name, *fields = message.split(" ")
    return name in events and all(_FIELD.fullmatch(field) for field in fields)


def problems(
    entries: Iterable[dict[str, object]],
    events: set[str],
    lines: set[str],
    markers: list[str],
) -> list[str]:
    """Give each line of the app's that is not a fixed event, or holds a marker."""
    found: list[str] = []
    for entry in entries:
        if not str(entry.get("subsystem", "")).startswith(SUBSYSTEM):
            continue
        message, at = str(entry.get("eventMessage", "")), entry.get("timestamp")
        if any(marker in message for marker in markers):
            found.append(f"{at}: a line holds a typed marker")
        elif not fits(message, events, lines):
            found.append(f"{at}: a line is not one of the app's events")
    return found


def entries_in(path: Path) -> list[dict[str, object]]:
    """Give the log's entries, one JSON object a line, as `log show` writes them."""
    found: list[dict[str, object]] = []
    for text in path.read_text(encoding="utf-8").splitlines():
        # `log show` begins with a line that says what it filtered on.
        if text.startswith("{"):
            found.append(json.loads(text))
    return found


def main(argv: list[str]) -> int:
    """Check one exported log, print the problems, and fail on any."""
    parser = argparse.ArgumentParser(prog="app_log_check", description=__doc__)
    parser.add_argument("log", type=Path, help="`log show --style ndjson` output")
    parser.add_argument("--marker", action="append", default=[], help="a typed marker")
    args = parser.parse_args(argv)
    entries = entries_in(args.log)
    found = problems(entries, known_events(SOURCES), whole_lines(SOURCES), args.marker)
    for problem in found:
        print(problem)
    ours = sum(
        str(entry.get("subsystem", "")).startswith(SUBSYSTEM) for entry in entries
    )
    print(f"{ours} lines of the app's, {len(found)} problems")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
