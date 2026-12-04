"""Two processes write one stage at once, each making, saving and discarding.

The stage starts missing, so both first race to make it. Then a fetch,
a save's pack and branch, a discard's ref deletes and its `gc` of one
process meet those of the other. Each holds the stage's lock for its
writes, so neither meets the other's half-done work: every call ends,
each save's commit holds its copy's change, and the stage is whole.
"""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from tests.contract.workspaces import GIT, made_up_source
from tests.workspace_kit import SHOP

ROOT = Path(__file__).parents[1]
EACH = 8


def start(
    root: Path, source: Path, go: Path, ids: list[str]
) -> subprocess.Popen[bytes]:
    argv = [sys.executable, "-m", "tests.workspace_lock_child"]
    argv += [str(root), str(source), str(go), *ids]
    child = subprocess.Popen(argv, cwd=ROOT, stdout=subprocess.PIPE)
    # Its imports take longer than a call, so the go waits for both.
    assert child.stdout is not None and child.stdout.readline() == b"ready\n"
    return child


def ended(child: subprocess.Popen[bytes]) -> list[dict[str, Any]]:
    out, _ = child.communicate(timeout=300)
    assert child.returncode == 0
    return [json.loads(line) for line in out.decode().splitlines()]


def stage_git(root: Path, *args: str) -> str:
    stage = root / "repos" / "shop.git"
    argv = [GIT, f"--git-dir={stage}", *args]
    return subprocess.run(argv, capture_output=True, check=True).stdout.decode()


def test_two_processes_that_make_save_and_discard_at_once_each_finish_every_call(
    tmp_path: Path,
) -> None:
    source = tmp_path / "sources" / "shop"
    made_up_source(source, SHOP)
    root = tmp_path / "workspaces"
    go = tmp_path / "go"
    ids = [[f"w{side}{n:02}" for n in range(EACH)] for side in "ab"]
    children: list[subprocess.Popen[bytes]] = []
    try:
        children += [start(root, source, go, side) for side in ids]
        go.touch()
        (*first, one), (*second, two) = (ended(child) for child in children)
    finally:
        for child in children:
            child.kill()
            child.wait()
    # The two ran at once, or the test met no race at all.
    assert one["began"] < two["ended"] and two["began"] < one["ended"]
    ends = first + second
    assert [end for end in ends if "failed" in end] == []
    assert sorted(end["id"] for end in ends) == sorted(ids[0] + ids[1])
    for end in ends:
        # A discarded save's commit stays in the stage for git's grace.
        text = stage_git(root, "show", f"{end['commit']}:shop/prices.py")
        assert text == f"ID = {end['id']!r}\n"
    stage_git(root, "fsck", "--strict", "--no-dangling")
    assert stage_git(root, "for-each-ref", "refs/heads/lamplighter") == ""
