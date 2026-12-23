"""Programs that stand in for the `osascript` that runs macOS's name finder."""

import json
import sys


def python(code: str) -> tuple[str, ...]:
    """Give a program that runs `code`."""
    return (sys.executable, "-c", code)


def finding(*people: str) -> tuple[str, ...]:
    """Give a program that finds these people in the passages it is given."""
    return python(
        "import json, sys\n"
        f"people = json.loads({json.dumps(people)!r})\n"
        "passages = json.load(sys.stdin)\n"
        "found = [name for text in passages for name in people if name in text]\n"
        "print(json.dumps(found))\n"
    )
