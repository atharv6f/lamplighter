"""What a challenge to save a repository says, one line for each thing that changes.

The harness writes the lines. A value you typed, such as a folder, an
address or a test command, is a line of its own marked as yours, so no
harness line ever carries words it did not write.
"""

from lamplighter.core.link.confirm_level import Difference
from lamplighter.core.link.marked_text import marked
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_records import MarkedText

# What a line about one field says before the value it shows.
_SAID = {
    "path": "It is copied from this folder:",
    "default_branch": "A copy starts from this branch:",
    "remote": "A copy may push here, after your yes:",
    "github": "A review reads this repository on GitHub:",
    "test_command": "A change is judged by running these tests:",
}
_GONE = {
    "remote": "A copy can no longer push anywhere.",
    "github": "It can no longer be reviewed.",
}


def repo_lines(
    name: str, differences: tuple[Difference, ...]
) -> tuple[MarkedText, ...]:
    """Give the lines that say what saving the repository `name` changes."""
    lines: list[MarkedText] = []
    for difference in differences:
        lines += _lines(name, difference)
    return tuple(lines)


def _lines(name: str, difference: Difference) -> list[MarkedText]:
    after = difference.after
    match difference.field:
        case "repo":
            return [
                marked("Add a repository coding sessions may copy:", "harness"),
                marked(name, "you"),
            ]
        case "test_seconds":
            assert type(after) is int, after
            return [marked(f"Its tests may run for {_minutes(after)}.", "harness")]
        case field if after is None:
            return [marked(_GONE[field], "harness")]
        case field:
            return [marked(_SAID[field], "harness"), marked(_shown(after), "you")]


def _shown(value: JsonValue) -> str:
    # A test command is its words, joined as you would type them.
    if isinstance(value, list):
        return " ".join(str(word) for word in value)
    return str(value)


def _minutes(seconds: int) -> str:
    if seconds % 60:
        return f"{seconds} seconds"
    return "1 minute" if seconds == 60 else f"{seconds // 60} minutes"
