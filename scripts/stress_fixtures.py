"""Writes stress copies of the Mac app's fixtures, to look at long and odd text.

Each copy changes only the words a person reads: every `name` and `text`
value with a space in it. Ids, times and other fields stay as they are, so
a copy still reads as the fixture it came from. The copies go in a build
folder, one folder per kind of stress, for the trial app to step through
(`--fixtures mac/build/stress/long`) and for checks that look at layout.

Usage: uv run python scripts/stress_fixtures.py [--out mac/build/stress]
"""

import argparse
import json
import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

FIXTURES = Path(__file__).resolve().parent.parent / "mac" / "Fixtures"

# Made-up words only. The scripts line holds Arabic, Hebrew, Japanese, Hindi
# and emoji; the unseen line holds a zero-width space, a right-to-left
# override with its end mark, and a tag character, which the app must spell
# out rather than obey.
_FILLER = "and a little more about the made-up trip to the coast"
_UNBROKEN = "/Users/made-up/" + "a-very-long-folder-name-with-no-space-" * 8
_SCRIPTS = "مرحبا بالعالم שלום עולם 東京の天気 नमस्ते 🚀🌊"
_UNSEEN = "zero\u200bwidth \u202eright to left\u202c tag\U000e0041"


def longer(words: str) -> str:
    """The words made about 120 characters long, or three times as long."""
    grown = words
    while len(grown) < max(120, 3 * len(words)):
        grown = f"{grown} {_FILLER}"
    return grown


def unbroken(words: str) -> str:
    """The words with a 300-character path that has no space to wrap at."""
    return f"{words} {_UNBROKEN}"


def other_scripts(words: str) -> str:
    """The words with right-to-left scripts, Japanese, Hindi and emoji."""
    return f"{words} {_SCRIPTS}"


def unseen(words: str) -> str:
    """The words with characters that show nothing or change direction."""
    return f"{words} {_UNSEEN}"


STRESSES: dict[str, Callable[[str], str]] = {
    "long": longer,
    "unbroken": unbroken,
    "scripts": other_scripts,
    "unseen": unseen,
}

_READ_FIELDS = {"name", "text"}
_UNSEEN_CHARACTERS = set("\u200b\u202e\u202c\U000e0041")


def marked(record: dict[str, Any]) -> dict[str, Any]:
    """A text record whose `unseen` list also marks the unseen characters
    the stress added, one range each, as the service marks them."""
    text, ranges = record.get("text"), record.get("unseen")
    if not isinstance(text, str) or not isinstance(ranges, list):
        return record
    held = cast(list[dict[str, Any]], ranges)
    known = {(mark["start"], mark["end"]) for mark in held}
    added = [
        {"start": at, "end": at + 1, "name": unicodedata.name(character)}
        for at, character in enumerate(text)
        if character in _UNSEEN_CHARACTERS and (at, at + 1) not in known
    ]
    return {**record, "unseen": [*held, *added]}


def stressed(value: Any, change: Callable[[str], str], field: str = "") -> Any:
    """A copy of a JSON value with the change made to every read field."""
    if isinstance(value, dict):
        record = cast(dict[str, Any], value)
        return marked(
            {key: stressed(item, change, key) for key, item in record.items()}
        )
    if isinstance(value, list):
        return [stressed(item, change, field) for item in cast(list[Any], value)]
    if isinstance(value, str) and field in _READ_FIELDS and " " in value:
        return change(value)
    return value


def write_copies(fixtures: Path, out: Path) -> int:
    """Writes every stress copy of every fixture; returns how many."""
    count = 0
    for kind, change in STRESSES.items():
        for source in sorted(fixtures.glob("*/*.json")):
            target = out / kind / source.parent.name / source.name
            target.parent.mkdir(parents=True, exist_ok=True)
            copy = stressed(json.loads(source.read_text()), change)
            target.write_text(json.dumps(copy, ensure_ascii=False, indent=1) + "\n")
            count += 1
    return count


def main() -> None:
    """Reads the output folder from the command line and writes the copies."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=FIXTURES.parent / "build" / "stress"
    )
    count = write_copies(FIXTURES, parser.parse_args().out)
    print(f"Wrote {count} stress fixtures.")


if __name__ == "__main__":
    main()
