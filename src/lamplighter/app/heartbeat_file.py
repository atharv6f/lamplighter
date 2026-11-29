"""The file the service writes at every tick, which says when it was last alive."""

from datetime import datetime
from pathlib import Path

from lamplighter.adapters.drive import replace_flushed
from lamplighter.ports import Failure, is_time_text, utc_text

HEARTBEAT_FILE = "heartbeat"
_SOURCE = "HeartbeatFile"


def write_heartbeat(folder: Path, now: datetime) -> Failure | None:
    """Save `now` as the time the service was last alive, as a whole new copy."""
    path = folder / HEARTBEAT_FILE
    try:
        replace_flushed(path, utc_text(now).encode("ascii"))
    except OSError as error:
        return Failure(
            kind="unavailable",
            effect="unknown",
            message=f"{path} could not be saved: {error.strerror}.",
            source=_SOURCE,
        )
    return None


def last_alive(folder: Path) -> datetime | None:
    """Give the time the service was last alive, or None with no readable file.

    A file that does not read is the same as none: it only ever adds a
    notice or a line of status, and a kill cannot leave half of one.
    """
    try:
        text = (folder / HEARTBEAT_FILE).read_bytes()
    except OSError:
        return None
    if not text.isascii() or not is_time_text(text.decode("ascii")):
        return None
    return datetime.fromisoformat(text.decode("ascii"))
