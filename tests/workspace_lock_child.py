"""A process that makes, saves and discards workspaces of one stage, for the lock test.

    python -m tests.workspace_lock_child <root> <source> <go> <id>...

It builds the workspace as the service does, prints `ready`, and waits
until the file `go` is there, so that two of it start at once. Then for
each id in turn it makes a workspace, changes its copy, saves it and
discards it, and prints one JSON line: the commit the save made, and the
message of the call that failed. Its last line is when its calls began
and ended, on the clock every process of the machine shares.
"""

import asyncio
import json
import os
import sys
import time
from pathlib import Path

from lamplighter.adapters import FakeWallProcesses, SystemClock
from lamplighter.adapters.git_workspace import GitRepo, GitWorkspace
from lamplighter.ports import CopyWall, Executor, Failure, Snapshot
from tests.contract.workspaces import GIT, UV
from tests.direct_executor import DirectExecutor
from tests.github_sign_in import no_fetch
from tests.workspace_kit import CODE_RULES, NOW, code_request


def workspace(root: str, source: str) -> GitWorkspace:
    """Give the workspace over the shop at `source`, as the test makes it."""
    repo = GitRepo("shop", source, "main", CODE_RULES)
    path = os.environ.get("PATH", "/usr/bin:/bin")
    return GitWorkspace(
        root, {"shop": repo}, GIT, UV, path, _walls, FakeWallProcesses(), no_fetch
    )


def _walls(wall: CopyWall) -> Executor:
    return DirectExecutor(Path(wall.work), SystemClock())


async def _one(made: GitWorkspace, workspace_id: str) -> dict[str, object]:
    handle = await made.create(workspace_id, code_request(), NOW)
    if isinstance(handle, Failure):
        return {"failed": f"create: {handle.message}"}
    # Each save has a change of its own, so each makes a new commit.
    Path(handle.folder, "shop", "prices.py").write_text(f"ID = {workspace_id!r}\n")
    saved = await made.diff(workspace_id, NOW)
    if not isinstance(saved, Snapshot) or saved.commit is None:
        return {"failed": f"save: {saved}"}
    discarded = await made.discard(workspace_id)
    if discarded is not None:
        return {"failed": f"discard: {discarded.message}", "commit": saved.commit}
    return {"commit": saved.commit}


def main(root: str, source: str, go: str, ids: list[str]) -> None:
    """Wait for `go`, then make, save and discard each id, and print each end."""
    made = workspace(root, source)
    print("ready", flush=True)
    while not os.path.exists(go):
        time.sleep(0.001)
    began = time.monotonic_ns()
    for workspace_id in ids:
        ended = asyncio.run(_one(made, workspace_id))
        print(json.dumps({"id": workspace_id, **ended}), flush=True)
    print(json.dumps({"began": began, "ended": time.monotonic_ns()}), flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:])
