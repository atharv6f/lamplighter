"""Plants each example check on this Mac, behind its real wall, and counts its catches.

    uv run python -m scripts.measure.planted_rates

Each check of `examples/checks` is added and planted as the README says,
by the `checks` command's own code, on a store, work folder and ledger of
its own, so no row lands in your bench's ledger. No model is called.

Rule: the counts are written down. A check labelled `verifies` that misses
a case is fixed or relabelled before the layer is done.
"""

import argparse
import asyncio
import io
import shutil
import tempfile
from dataclasses import replace
from pathlib import Path

from lamplighter.adapters import FileLedger
from lamplighter.app.bench_settings import BenchSettings
from lamplighter.app.checks import checks_command
from lamplighter.app.config import load_config
from lamplighter.app.main import check_parts
from lamplighter.ports import Failure, PlantedBody, PlantedRow
from scripts.measure.own_settings import REPO_ROOT, own_settings
from scripts.measure.verdict import judged

EXAMPLES = REPO_ROOT / "examples" / "checks"
CHECKS = ("csv-total", "notes-summary")


async def plant_each(settings: Path, bench: Path) -> str:
    """Add and plant each example check, saying yes to each question."""
    config = load_config(settings)
    made = BenchSettings(str(bench), "/usr/bin:/bin", 1, 1, concurrent_trials=1)
    out = io.StringIO()
    parts = replace(check_parts(config, made), ask=lambda: "yes\n", out=out, errors=out)
    for name in CHECKS:
        script = f"example-checks/{name}.sh"
        planted = f"example-checks/{name}.planted"
        added = argparse.Namespace(action="add", name=name, file=script)
        if await checks_command(parts, added) != 0:
            return out.getvalue()
        plant = argparse.Namespace(action="plant", name=name, source=planted)
        await checks_command(parts, plant)
    return out.getvalue()


def planted_bodies(ledger: Path) -> list[PlantedBody]:
    """Give the body of each planted row of the ledger, in order."""
    rows = asyncio.run(FileLedger(ledger).rows())
    if isinstance(rows, Failure):
        raise SystemExit(f"The ledger could not be read: {rows.message}")
    return [row.body for row in rows if isinstance(row, PlantedRow)]


def main() -> int:
    """Plant the example checks on folders of their own, and judge the counts."""
    root = Path(tempfile.mkdtemp())
    try:
        own = own_settings(root)
        shutil.copytree(EXAMPLES, own.work / "example-checks", symlinks=True)
        printed = asyncio.run(plant_each(own.settings, root / "bench"))
        print(printed)
        ledger = root / "bench" / "ledger.jsonl"
        bodies = planted_bodies(ledger) if ledger.exists() else []
    finally:
        shutil.rmtree(root)
    lines: list[str] = []
    held = len(bodies) == len(CHECKS)
    for body in bodies:
        whole = body.caught == body.wrong and body.passed == body.right
        lines.append(
            f"{body.check} ({body.label}): caught {body.caught} of {body.wrong}"
            f" wrong, passed {body.passed} of {body.right} right"
        )
        if body.label == "verifies" and not whole:
            held = False
    saw = "; ".join(lines) or "no check was planted"
    rule = "counts written down; a `verifies` check misses no case"
    return judged("Planted catch rates", saw, rule, held)


if __name__ == "__main__":
    raise SystemExit(main())
