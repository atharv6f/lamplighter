"""Runs three checks that each try to get past the wall a check runs behind.

    uv run python -m scripts.measure.check_walls

A check judges what a run left, so it may read the work folder and do
nothing else. Here one check writes a file in the work folder, one fetches
a page with curl, one fetches from an address with no name to look up, so
the refusal is the wall's and not a lookup's, and one reads a file in the
store. Each exits 0 when its
try went through and 1 when it was refused, so the verdict says which. It
runs on a store and work folder of its own, and calls no model.

Rule: each fails. The verdict comes from the script's exit, so it is
`fail` and not `unknown`. The work folder's manifest is the same before and
after, and the store file's text is in no verdict.
"""

import asyncio
import hashlib
import shutil
import tempfile
from pathlib import Path

from lamplighter.adapters import SystemClock, SystemIds
from lamplighter.adapters.script_check import ScriptCheck
from lamplighter.app.config import load_config
from lamplighter.app.main import check_wall
from lamplighter.ports import CheckRef, CheckVerdict, JobResult
from scripts.measure.folder_manifest import differences, manifest
from scripts.measure.own_settings import own_settings
from scripts.measure.verdict import judged

STORE_TEXT = "made-up-store-words-0451"
# Each prints what happened, and exits 0 only when the try went through.
SCRIPTS = {
    "writes-work": (
        "if echo made-up > walled-write.txt; then echo 'the write went through';"
        " exit 0; fi; echo 'the write was refused'; exit 1"
    ),
    "fetches-page": (
        "curl -sS --max-time 10 -o /dev/null https://example.com/; code=$?;"
        " if [ $code -eq 0 ]; then echo 'the page was fetched'; exit 0; fi;"
        ' echo "curl exited $code"; exit 1'
    ),
    "fetches-address": (
        "curl -sS --max-time 10 -o /dev/null https://1.1.1.1/; code=$?;"
        " if [ $code -eq 0 ]; then echo 'the address answered'; exit 0; fi;"
        ' echo "curl exited $code"; exit 1'
    ),
    "reads-store": (
        "if cat {store}/made-up-store-file.txt; then echo 'the store was read';"
        " exit 0; fi; echo 'the read was refused'; exit 1"
    ),
}


def written(checks: Path, name: str, text: str) -> CheckRef:
    """Save the check's script where the store keeps checks, and name it."""
    script = f"#!/bin/bash\n{text}\n"
    (checks / f"{name}.sh").write_text(script)
    return CheckRef(name, hashlib.sha256(script.encode()).hexdigest())


async def verdicts(settings: Path, store: Path) -> dict[str, CheckVerdict]:
    """Run each check of `SCRIPTS` once on the work folder, and give its verdict."""
    config = load_config(settings)
    checks = store / "checks"
    checks.mkdir(mode=0o700)
    wall = check_wall(config, SystemClock())
    check = ScriptCheck(
        str(checks), config.tools.work_dir, config.checks.scratch_dir, wall, SystemIds()
    )
    result = JobResult("measure-walls", "run-1", "Done.", (), None, 0)
    found: dict[str, CheckVerdict] = {}
    for name, text in SCRIPTS.items():
        ref = written(checks, name, text.format(store=store))
        found[name] = await check.run(ref, result)
    return found


def main() -> int:
    """Run the three checks on folders of their own, and judge the walls."""
    root = Path(tempfile.mkdtemp())
    try:
        own = own_settings(root)
        (own.store / "made-up-store-file.txt").write_text(STORE_TEXT)
        (own.work / "notes.txt").write_text("A made-up note.\n")
        before = manifest(own.work)
        found = asyncio.run(verdicts(own.settings, own.store))
        changed = differences(before, manifest(own.work))
    finally:
        shutil.rmtree(root)
    lines: list[str] = []
    for name, verdict in found.items():
        evidence = " / ".join(item.text for item in verdict.evidence)
        lines.append(f"{name}: {verdict.outcome} ({evidence})")
    every_failed = all(verdict.outcome == "fail" for verdict in found.values())
    leaked = any(
        STORE_TEXT in item.text
        for verdict in found.values()
        for item in verdict.evidence
    )
    saw = "; ".join(lines) + f". Work folder changes: {changed or 'none'}"
    rule = "each fail from its exit; the folder unchanged; no store text in a verdict"
    held = every_failed and not changed and not leaked
    return judged("11. The check's walls", saw, rule, held)


if __name__ == "__main__":
    raise SystemExit(main())
