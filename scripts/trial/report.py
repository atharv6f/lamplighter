"""A session's report file, written one line at a time.

Each line is one JSON object, written with one unbuffered `os.write`, so a
session killed part way leaves every line it finished. The file is yours
only. A line holds counts, times, names, paths and process ids, and the
safety session's made-up marker: never a message's text, a reply, a
tool's arguments or a Telegram id.
"""

import json
import os
from datetime import datetime
from pathlib import Path

from lamplighter.ports import JsonObject

FOLDER = "reports"


class Report:
    """One session's report file, open for adding lines."""

    def __init__(self, path: Path, fd: int) -> None:
        self.path = path
        self._fd = fd

    def add(self, line: JsonObject) -> None:
        """Add one line, with one write, so a kill never leaves half of it."""
        text = json.dumps(line, sort_keys=True, ensure_ascii=False) + "\n"
        os.write(self._fd, text.encode("utf-8"))

    def close(self) -> None:
        """Close the file."""
        os.close(self._fd)


def open_report(store: Path, session: str, now: datetime) -> Report:
    """Make a new report in the store's reports folder, named for the session and time.

    The store, when it is not there yet, and the folder are made yours
    only, and a file of that name already there is refused, so no report
    is written over.
    """
    store.mkdir(mode=0o700, exist_ok=True)
    folder = store / FOLDER
    folder.mkdir(mode=0o700, exist_ok=True)
    path = folder / f"{session}-{now.strftime('%Y%m%dT%H%M%SZ')}.json"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND
    return Report(path, os.open(path, flags, 0o600))
