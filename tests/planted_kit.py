"""A made-up check with its planted cases, and the parts to plant it.

The check runs Python for real, behind the executor with no wall, so a plant
runs on Linux too. The real wall is macOS's, tested in `test_wall.py`.
"""

import io
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lamplighter.adapters import CountingIds, FileLedger, SystemClock
from lamplighter.adapters.builtin_tools import ToolSettings, command_env
from lamplighter.adapters.script_check import ScriptCheck
from lamplighter.app.check_parts import CheckParts
from lamplighter.ports import Check, Executor
from tests.direct_executor import DirectExecutor
from tests.fake_clock import FakeClock

NAME = "made-up-total"
# Passes when total.txt holds 6, and says what it found either way. It
# leaves a file behind, so a test can see which folder it ran in.
TOTAL = b"""#!/usr/bin/env python3
# strength: verifies
import pathlib, sys
pathlib.Path("left-by-the-check").touch()
total = pathlib.Path("total.txt")
found = total.read_text().strip() if total.exists() else ""
if found == "6":
    print("total.txt holds 6")
    sys.exit(0)
print(f"total.txt holds '{found}', not 6")
sys.exit(1)
"""
# Five wrong totals and two right ones: each case is its expect and the
# text of total.txt, or None for a run that wrote no total.
CASES: dict[str, tuple[str, str | None]] = {
    "off-by-one": ("wrong", "7"),
    "wrong-column": ("wrong", "12"),
    "empty": ("wrong", ""),
    "missing": ("wrong", None),
    "last-row-left-out": ("wrong", "5"),
    "right-total": ("right", "6"),
    "right-again": ("right", "6"),
}


@dataclass
class Planting:
    """The parts of a plant, what it printed, and its folders."""

    parts: CheckParts
    out: io.StringIO
    errors: io.StringIO
    root: Path
    # What `ask` gives, last first: one yes unless a test says otherwise.
    answers: list[str]
    # A check of any checks folder, run in a work folder, as a try's is.
    check_of: Callable[[Path, str], Check]

    @property
    def work(self) -> Path:
        return Path(self.parts.work_dir)

    @property
    def checks(self) -> Path:
        return self.parts.checks_dir

    def put(self, script: bytes = TOTAL, name: str = NAME) -> None:
        self.checks.mkdir(parents=True, exist_ok=True)
        (self.checks / f"{name}.sh").write_bytes(script)

    def plant_cases(
        self, cases: dict[str, tuple[str, str | None]] = CASES, name: str = NAME
    ) -> Path:
        folder = self.checks / f"{name}.planted"
        for case, (expect, total) in cases.items():
            put_case(folder / case, expect, total)
        return folder

    def ledger_rows(self) -> list[dict[str, Any]]:
        lines = (self.root / "bench" / "ledger.jsonl").read_text().splitlines()
        return [json.loads(line) for line in lines]


def put_case(
    folder: Path,
    expect: str,
    total: str | None,
    reply: str = "The total is in total.txt.",
) -> None:
    """Write one planted case whose work folder holds the total, if any."""
    (folder / "work").mkdir(parents=True)
    (folder / "expect").write_text(f"{expect}\n")
    (folder / "reply.txt").write_text(reply)
    if total is not None:
        (folder / "work" / "total.txt").write_text(f"{total}\n")


def planting(root: Path) -> Planting:
    """Give the parts of a plant over folders under `root`, with a ledger of its own."""
    store = root / "store"
    checks = store / "checks"
    scratch = root / "check-scratch"
    bench = root / "bench"
    bench.mkdir()
    ids = CountingIds("made-up")

    def wall(work: str, own: str) -> tuple[Executor, dict[str, str]]:
        return DirectExecutor(Path(work), SystemClock()), command_env(
            _settings(work, own)
        )

    def check_of(folder: Path, work: str) -> Check:
        return ScriptCheck(str(folder), work, str(scratch), wall, ids)

    def check_in(work: str) -> Check:
        return check_of(checks, work)

    work = root / "work"
    work.mkdir()
    answers = ["yes"]
    out, errors = io.StringIO(), io.StringIO()
    parts = CheckParts(
        checks_dir=checks,
        store_dir=store,
        scratch_dir=scratch,
        check_in=check_in,
        ledger=FileLedger(bench / "ledger.jsonl"),
        clock=FakeClock(),
        ids=ids,
        root=root,
        work_dir=str(work),
        ask=answers.pop,
        out=out,
        errors=errors,
    )
    return Planting(parts, out, errors, root, answers, check_of)


def _settings(work: str, scratch: str) -> ToolSettings:
    return ToolSettings(
        work_dir=work,
        scratch_dir=scratch,
        shell_path="/usr/bin:/bin",
        shell_default_seconds=120,
        shell_max_seconds=600,
        output_cap_chars=30_000,
        fetch_max_bytes=5_242_880,
        fetch_seconds=30,
    )
