"""The `safety` session's marker: a made-up ping URL in the trial's Keychain.

The trial reads its ping URL from the Keychain when it starts. The session
puts a URL there that holds a new random id, plays its chats, and then
looks for the id in the trial's store and logs, where no secret may be.
The id goes into the session's report before the item is added, so a
session that dies before it takes the item away leaves a line the next
one finds and acts on.
"""

import json
from pathlib import Path

from lamplighter.adapters.heartbeat_ping import PING_NAME
from lamplighter.ports import Secret
from scripts.trial.macos import Run

# Healthchecks.io answers a ping for an id no check has with "not found",
# and keeps nothing of it.
PING_URL = "https://hc-ping.com/"
# The report lines that say a marker was added, and taken away again.
MARKER_ADDED = "marker"
MARKER_REMOVED = "marker_removed"
# What `security` exits with when it finds no such item.
_NOT_FOUND = 44


def marker_url(marker: str) -> Secret:
    """Give the ping URL that holds `marker`, in the form the trial takes."""
    return Secret(PING_NAME, f"{PING_URL}{marker}")


def ping_item_there(run: Run, service: str) -> bool | None:
    """Say whether the Keychain has a ping URL under `service`, or None if unknown.

    It asks with neither `-w` nor `-g`, so `security` prints the item's
    attributes and never its value.
    """
    ran = run(
        ["security", "find-generic-password", "-s", service, "-a", PING_NAME], 30.0
    )
    if ran.status == 0:
        return True
    return False if ran.status == _NOT_FOUND else None


def markers_left(reports: Path) -> list[str]:
    """Give each marker an earlier safety report added and none took away."""
    added: list[str] = []
    removed: set[str] = set()
    for report in sorted(reports.glob("safety-*.json")):
        for text in report.read_text().splitlines():
            line = json.loads(text)
            if line.get("kind") == MARKER_ADDED:
                added.append(str(line["marker"]))
            elif line.get("kind") == MARKER_REMOVED:
                removed.add(str(line["marker"]))
    return [marker for marker in added if marker not in removed]


def files_holding(folder: Path, marker: str) -> list[str]:
    """Give the path, under `folder`, of each file there that holds `marker`.

    Only plain files are read, so not the socket.
    """
    wanted = marker.encode()
    return sorted(
        str(path.relative_to(folder))
        for path in folder.rglob("*")
        if path.is_file() and not path.is_symlink() and wanted in path.read_bytes()
    )
