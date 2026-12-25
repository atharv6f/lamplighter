"""What a check's planted cases measured, as the measured file beside it records."""

import os
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters.drive import flush_folder, write_flushed
from lamplighter.ports import (
    LEAST_RIGHT_CASES,
    LEAST_WRONG_CASES,
    JsonValue,
    Measured,
    PlantedBody,
    Strength,
    read_saved_json,
    saved_json,
)

# The file holds seven short values, so anything larger is not one. The
# bound also keeps nesting far below the depth where reading JSON fails.
MOST_MEASURED_BYTES = 4_096
_KEYS = {"v", "check_hash", "wrong", "caught", "right", "passed", "row_id"}


def measured_path(checks_dir: Path, name: str) -> Path:
    """Give where the measured file of the check `name` lives."""
    return checks_dir / f"{name}.measured.json"


@dataclass(frozen=True, slots=True)
class Counts:
    """How many wrong cases a plant had and caught, and right ones it had and passed."""

    wrong: int
    caught: int
    right: int
    passed: int


def measured_counts(path: Path, check_hash: str) -> Counts | None:
    """Give the counts the measured file holds for this hash, or None.

    None is a file that is missing, cannot be read, is not of the one
    shape, counts fewer than 5 wrong or 2 right cases, or is for another
    hash: those counts say nothing about the bytes of this hash.
    """
    return _counts(_saved(path), check_hash)


def measured_row_id(path: Path, check_hash: str) -> str | None:
    """Give the ledger row the measured file's counts came from, or None.

    None wherever `measured_counts` gives None: no counts of this hash.
    """
    found = _saved(path)
    if _counts(found, check_hash) is None or not isinstance(found, dict):
        return None
    row_id = found["row_id"]
    return row_id if isinstance(row_id, str) else None


def _saved(path: Path) -> JsonValue:
    # The file's JSON, or None for a file that is missing, cannot be read,
    # is too large to be one, or is not JSON.
    try:
        with path.open("rb") as file:
            data = file.read(MOST_MEASURED_BYTES + 1)
    except OSError:
        return None
    if len(data) > MOST_MEASURED_BYTES:
        return None
    try:
        return read_saved_json(data.decode("utf-8"))
    except ValueError:
        # Bytes that are not UTF-8 are a ValueError too.
        return None


def measured_of(path: Path, check_hash: str) -> Measured:
    """Say what the planted cases of this hash measured.

    Clean is every wrong case caught and every right case passed. A check
    that failed a right case is too strict, also when it missed a wrong one:
    its fails say nothing then, which matters more than what it lets pass.
    None is no counts for this hash, as `measured_counts` says.
    """
    counts = measured_counts(path, check_hash)
    if counts is None:
        return "none"
    if counts.passed < counts.right:
        return "too_strict"
    return "clean" if counts.caught == counts.wrong else "missed"


def write_measured(path: Path, body: PlantedBody, row_id: str) -> None:
    """Write the counts of a plant as the measured file, whole or not at all.

    It is written beside as a new file, forced to the drive, and renamed
    over the old one, so a kill leaves the old counts or the new. Raises
    OSError when the drive refuses.
    """
    counts = {
        "v": 1,
        "check_hash": body.check_hash,
        "wrong": body.wrong,
        "caught": body.caught,
        "right": body.right,
        "passed": body.passed,
        "row_id": row_id,
    }
    new = path.with_name(f"{path.name}.new")
    write_flushed(new, saved_json(counts).encode("utf-8"), os.O_TRUNC)
    os.replace(new, path)
    flush_folder(path.parent)


def strength_of(label: Strength, measured: Measured) -> Strength:
    """Give the verdict's strength: `verifies` only when so labelled and clean."""
    return (
        "verifies" if label == "verifies" and measured == "clean" else "necessary_only"
    )


def _counts(found: JsonValue, check_hash: str) -> Counts | None:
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
    if wrong < LEAST_WRONG_CASES or right < LEAST_RIGHT_CASES:
        return None
    if caught > wrong or passed > right:
        return None
    return Counts(wrong, caught, right, passed)
