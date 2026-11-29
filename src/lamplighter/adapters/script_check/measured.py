"""What a check's planted cases measured, as the measured file beside it records."""

from pathlib import Path

from lamplighter.ports import JsonValue, Measured, Strength, read_saved_json

LEAST_WRONG = 5
LEAST_RIGHT = 2
# The file holds seven short values, so anything larger is not one. The
# bound also keeps nesting far below the depth where reading JSON fails.
MOST_MEASURED_BYTES = 4_096
_KEYS = {"v", "check_hash", "wrong", "caught", "right", "passed", "row_id"}


def measured_path(checks_dir: Path, name: str) -> Path:
    """Give where the measured file of the check `name` lives."""
    return checks_dir / f"{name}.measured.json"


def measured_of(path: Path, check_hash: str) -> Measured:
    """Say what the planted cases of this hash measured: clean, missed or none.

    Clean is every wrong case caught and every right case passed. A file
    that is missing, cannot be read, is not of the one shape, counts fewer
    than 5 wrong or 2 right cases, or is for another hash, is none: those
    counts say nothing about the bytes that ran.
    """
    try:
        with path.open("rb") as file:
            data = file.read(MOST_MEASURED_BYTES + 1)
    except OSError:
        return "none"
    if len(data) > MOST_MEASURED_BYTES:
        return "none"
    try:
        found = read_saved_json(data.decode("utf-8"))
    except ValueError:
        # Bytes that are not UTF-8 are a ValueError too.
        return "none"
    counts = _counts(found, check_hash)
    if counts is None:
        return "none"
    wrong, caught, right, passed = counts
    return "clean" if (caught, passed) == (wrong, right) else "missed"


def strength_of(label: Strength, measured: Measured) -> Strength:
    """Give the verdict's strength: `verifies` only when so labelled and clean."""
    return (
        "verifies" if label == "verifies" and measured == "clean" else "necessary_only"
    )


def _counts(found: JsonValue, check_hash: str) -> tuple[int, int, int, int] | None:
    """Give wrong, caught, right and passed, when the file is of the one shape."""
    if not isinstance(found, dict) or set(found) != _KEYS:
        return None
    row_id = found["row_id"]
    if found["check_hash"] != check_hash or not isinstance(row_id, str) or not row_id:
        return None
    named = ("v", "wrong", "caught", "right", "passed")
    # True and False are ints to Python, and are not counts.
    v, wrong, caught, right, passed = (
        count if isinstance(count, int) and not isinstance(count, bool) else -1
        for count in (found[key] for key in named)
    )
    if v != 1 or min(wrong, caught, right, passed) < 0:
        return None
    if wrong < LEAST_WRONG or right < LEAST_RIGHT:
        return None
    if caught > wrong or passed > right:
        return None
    return wrong, caught, right, passed
