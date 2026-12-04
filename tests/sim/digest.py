"""The digest of a seed's run: `python -m tests.sim.digest <seed> <folder> [<lines>]`.

It plays the seed's stretch with its drawn plan in a new store in
`<folder>`, which must not yet be there and is taken away after, and
prints the SHA-256 of the run's lines, in order: every event of every
session, by session id then seq, with its `at` and `event_id`; every
row of the inbox and the outbox, in the store's order; every effect and
every job's occurrence; and what the outside saw. The same seed in the
same folder must give the same digest in any process, whatever its
`PYTHONHASHSEED`: a set iterated where order counts, a read of the real
clock or a new random id shows up as another digest. The folder counts,
as the paths in the settings are hashed into the requests' events. Given
a file, it also writes the lines there, one to a line, so a test can
show the first that differs.
"""

import hashlib
import json
import shutil
import sys
from dataclasses import fields
from pathlib import Path
from typing import cast

from lamplighter.ports import to_plain
from tests.faults.plan import draw_plan
from tests.own_folder_guard import guard
from tests.sim.outside import Outside, new_outside
from tests.sim.seeds import calm_points
from tests.sim.simulate import simulate
from tests.sim.stretch import draw_stretch


def seed_lines(seed: int, root: Path) -> list[str]:
    """Play the seed's stretch and drawn plan in `root`, and give the run's lines."""
    stretch = draw_stretch(seed)
    _, points = calm_points(stretch)
    root.mkdir()
    try:
        outside = new_outside(stretch, root)
        simulate(outside, draw_plan(seed, stretch, points))
        return run_lines(outside)
    finally:
        shutil.rmtree(root)


def run_lines(outside: Outside) -> list[str]:
    """Give a run's lines: what its store holds, then what the outside saw.

    Each line is the kind of thing it is, then the thing as JSON with its
    keys sorted.
    """
    saved = outside.saved()
    lines = [line_of("event", event) for event in saved.every_event()]
    lines += [line_of("inbox", row) for row in saved.inbox]
    lines += [line_of("outbox", row) for row in saved.outbox]
    lines += [line_of("effect", effect) for effect in saved.effects]
    lines += [line_of("occurrence", row) for row in saved.occurrences]
    seen = outside.seen()
    for field in fields(seen):
        value: object = getattr(seen, field.name)
        items = (
            cast(tuple[object, ...], value) if isinstance(value, tuple) else (value,)
        )
        lines += [line_of(field.name, item) for item in items]
    lines += [line_of("ending", ending) for ending in outside.endings]
    return lines


def digest(lines: list[str]) -> str:
    """Give the SHA-256 of the lines, in order, as hex."""
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def first_difference(one: list[str], other: list[str]) -> str:
    """Say where two runs' lines first differ: the line's number, then each run's."""
    for number, (left, right) in enumerate(zip(one, other, strict=False), start=1):
        if left != right:
            return f"line {number} differs:\n{left}\n{right}"
    shorter = min(len(one), len(other))
    return f"one run has {len(one)} lines and the other {len(other)}: same to {shorter}"


def line_of(kind: str, value: object) -> str:
    """Give one line: the kind, then the value as JSON with its keys sorted.

    A set, such as the jobs a tick saw open, is written sorted, as its
    order in memory follows the hash seed.
    """
    text = json.dumps(
        to_plain(value),
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=sorted,
    )
    return f"{kind} {text}"


def main(arguments: list[str]) -> None:
    """Print the digest of the seed's run, and write its lines to the file if given."""
    # No conftest runs in this process, so the settings would read your
    # real own folder into every request: the guard reads a made-up one.
    guard()
    lines = seed_lines(int(arguments[0]), Path(arguments[1]))
    if len(arguments) > 2:
        Path(arguments[2]).write_text("".join(f"{line}\n" for line in lines))
    print(digest(lines))


if __name__ == "__main__":
    main(sys.argv[1:])
