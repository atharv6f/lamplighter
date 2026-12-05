"""The `safety` session's marker: a made-up ping URL in the trial's Keychain.

The trial reads its ping URL from the Keychain when it starts. The session
puts a URL there that holds a new random id, plays its chats, and then
looks for the id in the trial's store and logs, where no secret may be.
The id goes into the session's report before the item is added, so a
session that dies before it takes the item away leaves a line the next
one finds and acts on.
"""

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from lamplighter.adapters.heartbeat_ping import PING_NAME
from lamplighter.ports import Secret
from scripts.trial.macos import Run

# Healthchecks.io answers a ping for an id no check has with "not found",
# and keeps nothing of it.
PING_URL = "https://hc-ping.com/"
# The report lines that say a marker was added, and that nothing is left
# to do for it.
MARKER_ADDED = "marker"
MARKER_CLEARED = "marker_cleared"
# What `security` exits with when it finds no such item.
_NOT_FOUND = 44
# The time an item was last written, among the attributes `security` prints.
_CHANGED = re.compile(r'"mdat"<timedate>=0x[0-9A-Fa-f]+\s+"(\d{14})Z')
# An item written this long after a marker's line is that marker's: the
# line is written just before the item. The Keychain keeps whole seconds.
_WRITTEN_WITHIN = timedelta(minutes=2)


@dataclass(frozen=True, slots=True)
class PingItem:
    """What the Keychain says of the ping item, with no value.

    `there` is None when the Keychain could not be asked, and `changed`
    when it was last written, if it said.
    """

    there: bool | None
    changed: datetime | None


@dataclass(frozen=True, slots=True)
class Left:
    """A marker an earlier report added and never cleared, and when it was added."""

    marker: str
    at: datetime


def marker_url(marker: str) -> Secret:
    """Give the ping URL that holds `marker`, in the form the trial takes."""
    return Secret(PING_NAME, f"{PING_URL}{marker}")


def ping_item(run: Run, service: str) -> PingItem:
    """Ask the Keychain for the ping item under `service`, never its value.

    It asks with neither `-w` nor `-g`, so `security` prints the item's
    attributes and never its value.
    """
    ran = run(
        ["security", "find-generic-password", "-s", service, "-a", PING_NAME], 30.0
    )
    if ran.status == _NOT_FOUND:
        return PingItem(False, None)
    if ran.status != 0:
        return PingItem(None, None)
    found = _CHANGED.search(ran.output)
    if found is None:
        return PingItem(True, None)
    changed = datetime.strptime(found.group(1), "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    return PingItem(True, changed)


def markers_left(reports: Path) -> list[Left]:
    """Give each marker an earlier safety report added and none cleared."""
    added: list[Left] = []
    cleared: set[str] = set()
    for report in sorted(reports.glob("safety-*.json")):
        for text in report.read_text().splitlines():
            line = json.loads(text)
            if line.get("kind") == MARKER_ADDED:
                at = datetime.fromisoformat(str(line["at"]))
                added.append(Left(str(line["marker"]), at))
            elif line.get("kind") == MARKER_CLEARED:
                cleared.add(str(line["marker"]))
    return [left for left in added if left.marker not in cleared]


def written_for(item: PingItem, left: Left) -> bool:
    """Say whether the item was last written just after the marker's line.

    One written later is someone else's, such as your own ping URL added
    after a session died, and is never taken away.
    """
    if item.changed is None:
        return False
    since = item.changed - left.at.replace(microsecond=0)
    return timedelta(0) <= since <= _WRITTEN_WITHIN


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
