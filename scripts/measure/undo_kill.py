"""Kills `lamplighter undo` while it puts 200 files back, then runs it again.

    uv run python -m scripts.measure.undo_kill

The real chat, on the real model, runs one command that changes 200 files
of a made-up work folder of its own. `lamplighter undo` takes it back with
your yes typed for it, and is killed with SIGKILL 0.2 seconds after the
first file is back. Then the command is run again with nothing typed. If
the undo was over before the kill, it is tried again on a fresh folder,
killed sooner. It costs one or two model calls a try.

Rule: the second run finishes the saved plan without a new question. The
folder's manifest equals the one before. The ledger holds each undo item
once, and it is done.
"""

import asyncio
import os
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

from lamplighter.adapters import SystemClock
from lamplighter.adapters.sqlite import SqliteEffectLedger, open_database
from lamplighter.core.undo_plan import UNDO_TOOL
from lamplighter.ports import Effect, Failure
from scripts.measure.chat_session import chat
from scripts.measure.folder_manifest import differences, manifest
from scripts.measure.lamplighter_cli import command_line, lamplighter
from scripts.measure.own_settings import REPO_ROOT, own_settings
from scripts.measure.session_cost import spent
from scripts.measure.store_reading import MOST_RECORD_BYTES
from scripts.measure.verdict import judged

SESSION = "measure-undo-kill"
FILES = 200
FILE_BYTES = 256 * 1024
COMMAND = "for i in $(seq -w 1 200); do echo changed > f$i.txt; done"
ASK = f"With the shell tool, run exactly this command, and nothing else: {COMMAND}"
# Seconds from the first file put back to the kill, one a try.
DELAYS = (0.2, 0.05, 0.0)
QUESTION = "Type yes to undo"


def seeded(work: Path) -> None:
    """Write 200 made-up files, each of a pattern of its own."""
    for number in range(1, FILES + 1):
        line = f"made-up file {number:03d}\n".encode()
        (work / f"f{number:03d}.txt").write_bytes(line * (FILE_BYTES // len(line)))


def first_back(work: Path) -> bool:
    """Say whether any file holds its made-up bytes again."""
    return any(
        (work / f"f{number:03d}.txt").stat().st_size > len("changed\n")
        for number in range(1, FILES + 1)
    )


def killed_undo(settings: Path, work: Path, delay: float) -> bool:
    """Start the undo, kill it `delay` seconds after the first file is back.

    Say whether it was killed while it still ran.
    """
    child = subprocess.Popen(
        command_line(settings, "undo", SESSION, "1"),
        cwd=REPO_ROOT,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    assert child.stdin is not None
    child.stdin.write("yes\n")
    child.stdin.close()
    deadline = time.monotonic() + 120
    while not first_back(work) and child.poll() is None:
        if time.monotonic() > deadline:
            child.kill()
            raise SystemExit("The undo put nothing back in 120 seconds.")
        time.sleep(0.002)
    time.sleep(delay)
    if child.poll() is not None:
        return False
    os.kill(child.pid, signal.SIGKILL)
    child.wait()
    return True


def undo_rows(store: Path) -> list[Effect]:
    """Give the ledger's undo rows of the session."""
    connection = open_database(store / "state.db", 5.0)
    if isinstance(connection, Failure):
        raise SystemExit(connection.message)
    try:
        ledger = SqliteEffectLedger(connection, SystemClock(), MOST_RECORD_BYTES)
        rows = asyncio.run(ledger.effects_of(SESSION))
    finally:
        connection.close()
    if isinstance(rows, Failure):
        raise SystemExit(rows.message)
    return [row for row in rows if row.action.tool == UNDO_TOOL]


def one_try(root: Path, delay: float) -> tuple[str, bool] | None:
    """Run the command, kill its undo, undo again, and judge it.

    None when the undo was over before the kill.
    """
    own = own_settings(root)
    seeded(own.work)
    before = manifest(own.work)
    chat(own.settings, SESSION, [ASK])
    spent(own.store, SESSION)
    changed = differences(before, manifest(own.work))
    if not killed_undo(own.settings, own.work, delay):
        return None
    mid = len(differences(before, manifest(own.work)))
    again = lamplighter(own.settings, "undo", SESSION, "1")
    left = differences(before, manifest(own.work))
    rows = undo_rows(own.store)
    keys = [row.effect_key for row in rows]
    once = len(keys) == len(set(keys)) and all(row.state == "done" for row in rows)
    asked = QUESTION in again.stdout
    saw = (
        f"the command changed {len(changed)} paths; killed {delay} s after the"
        f" first was back, with {mid} still to put back; the second run asked"
        f" again: {asked}, exit {again.returncode}; after it: {left or 'as before'};"
        f" undo rows {len(rows)}, states {[row.state for row in rows]}"
    )
    held = bool(changed) and again.returncode == 0 and not asked and not left
    return saw, held and once and bool(rows)


def main() -> int:
    """Try at each delay until a kill lands while the undo runs, and judge it."""
    rule = (
        "the second run finishes the saved plan with no new question; the"
        " manifest equals the one before; each undo item is in the ledger once"
    )
    for delay in DELAYS:
        root = Path(tempfile.mkdtemp())
        try:
            tried = one_try(root, delay)
        finally:
            shutil.rmtree(root)
        if tried is not None:
            saw, held = tried
            return judged("A kill during undo", saw, rule, held)
        print(f"The undo was over within {delay} s of the first file; trying sooner.")
    saw = "every undo was over before its kill"
    return judged("A kill during undo", saw, rule, False)


if __name__ == "__main__":
    raise SystemExit(main())
