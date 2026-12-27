"""Tells the pictures a commit changes from those this Mac always draws its own way.

The saved pictures were drawn on GitHub's Macs, and a few come out slightly
different here. So when pictures differ, the commit's branch point is drawn
on this Mac too. A picture that came out the same there, to the byte, is not
this commit's doing.
"""

import re
import shutil
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from scripts.mac_checks.one_command import Ended

# The last line of the gallery's tests counts what went wrong in them all.
ISSUES = re.compile(r"Test run with .* failed after .* with (\d+) issues?\.")


def judged(
    ended: Ended, printed: Path, pictures: Path, draw_before: Callable[[], Path]
) -> Ended:
    """Give the gallery's end again, with the pictures it is to be judged by.

    Those drawn as before the commit move from `differing` to `as-before`.
    The check passes when they are all that went wrong.
    """
    differing = pictures / "differing"
    if ended.outcome != "failed" or not differing.exists():
        return ended
    before = draw_before()
    same = [
        picture.relative_to(differing)
        for picture in differing.rglob("*.png")
        if _same_bytes(picture, before / picture.relative_to(differing))
    ]
    for name in same:
        kept = pictures / "as-before" / name
        kept.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(differing / name, kept)
    counted = ISSUES.findall(printed.read_text(errors="replace"))
    all_of_it = bool(counted) and int(counted[-1]) == len(same)
    end = "passed" if all_of_it else "failed"
    said = f"{end}, with {len(same)} pictures drawn as before this commit"
    return replace(ended, outcome=said)


def _same_bytes(one: Path, other: Path) -> bool:
    return other.exists() and one.read_bytes() == other.read_bytes()
