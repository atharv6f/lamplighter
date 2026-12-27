"""Tells the pictures a commit changes from those this Mac always draws its own way.

The saved pictures were drawn on GitHub's Macs, and a few come out slightly
different here. So when pictures differ, the commit's branch point is drawn
on this Mac too. A picture that came out the same there, to the byte, is not
this commit's doing, unless the commit changed the saved one.
"""

import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from scripts.mac_checks.one_command import Ended

# The last line of the gallery's tests counts what went wrong in them all.
ISSUES = re.compile(r"Test run with .* failed after .* with (\d+) issues?\.")


@dataclass(frozen=True)
class Before:
    """The pictures that differed at the branch point, and what was saved since.

    `saved_since` holds the file names of the saved pictures the commit
    changed. No two saved pictures of the gallery share a name.
    """

    differing: Path
    saved_since: frozenset[str]


@dataclass(frozen=True)
class NoComparison:
    """Why the commit's pictures could not be compared with earlier ones."""

    why: str


def judged(
    ended: Ended,
    printed: Path,
    pictures: Path,
    draw_before: Callable[[], Before | NoComparison],
) -> Ended:
    """Give the gallery's end again, with the pictures it is to be judged by.

    Those drawn as before the commit move from `differing` to `as-before`.
    The check passes when they are all that went wrong.
    """
    differing = pictures / "differing"
    if ended.outcome != "failed" or not differing.exists():
        return ended
    before = draw_before()
    if isinstance(before, NoComparison):
        return replace(ended, outcome=f"failed, compared with nothing: {before.why}")
    same = [
        picture.relative_to(differing)
        for picture in differing.rglob("*.png")
        if picture.name not in before.saved_since
        and _same_bytes(picture, before.differing / picture.relative_to(differing))
    ]
    for name in same:
        kept = pictures / "as-before" / name
        kept.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(differing / name, kept)
    end = "passed" if issues(printed) == len(same) else "failed"
    said = f"{end}, with {len(same)} pictures drawn as before this commit"
    return replace(ended, outcome=said)


def issues(printed: Path) -> int | None:
    """Count what went wrong in the gallery, or None when it did not get to its end."""
    counted = ISSUES.findall(printed.read_text(errors="replace"))
    return int(counted[-1]) if counted else None


def _same_bytes(one: Path, other: Path) -> bool:
    return other.exists() and one.read_bytes() == other.read_bytes()
