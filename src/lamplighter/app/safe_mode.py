"""The count of recent starts, which puts a service that keeps crashing in safe mode."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from lamplighter.adapters.drive import replace_flushed
from lamplighter.app.config import Instance, command_of
from lamplighter.app.service_log import log_shown
from lamplighter.ports import Failure, FailureEffect, is_time_text, utc_text

STARTS_FILE = "starts"


def safe_notice(instance: Instance) -> str:
    """Give the notice of safe mode: what to type to leave it, and where the log is."""
    return (
        "The service crashed again and again, so it is in safe mode. It runs"
        " nothing until you press Leave safe mode in the app, or type"
        f" {command_of(instance)} service resume on the Mac. Its log is"
        f" {log_shown(instance)}."
    )


SAFE_NOTICE = safe_notice("main")
# A start this long ago no longer counts. Five in this time is a crash
# every few minutes, which three in ten minutes would never see.
_KEPT_FOR = timedelta(hours=1)
_MOST_KEPT = 5
_CLOSE = timedelta(minutes=10)
_MOST_CLOSE = 3
_SOURCE = "SafeMode"
_log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Start:
    """One start of the service: its wall time and its process id."""

    at: datetime
    pid: int


def kept_starts(lines: Sequence[bytes], now: datetime) -> list[Start]:
    """Give the starts of the last hour, leaving out lines that do not read.

    A start after `now` is left out too, since a clock set back would
    otherwise keep it counted for as long as it was moved.
    """
    kept: list[Start] = []
    for line in lines:
        start = _start_of(line)
        if start is None:
            _log.warning("A line of the starts file that does not read was dropped.")
        elif now - _KEPT_FOR <= start.at <= now:
            kept.append(start)
    return kept


def is_safe(starts: Sequence[Start], now: datetime) -> bool:
    """Say whether the earlier starts mean this one is in safe mode."""
    close = [start for start in starts if now - start.at <= _CLOSE]
    return len(close) >= _MOST_CLOSE or len(starts) >= _MOST_KEPT


def count_start(folder: Path, now: datetime, pid: int) -> bool | Failure:
    """Add this start to the store's file of starts, and say whether it is safe mode.

    The file is read, cut to the last hour, and written back with this
    start added, as a whole new copy, so a kill leaves the old file or
    the new one.
    """
    path = folder / STARTS_FILE
    try:
        lines = path.read_bytes().splitlines()
    except FileNotFoundError:
        lines = []
    except OSError as error:
        return _failed(f"{path} could not be read: {error.strerror}.", "none")
    starts = kept_starts(lines, now)
    safe = is_safe(starts, now)
    written = [*starts, Start(now, pid)]
    text = "".join(f"{utc_text(start.at)} {start.pid}\n" for start in written)
    try:
        replace_flushed(path, text.encode("ascii"))
    except OSError as error:
        return _failed(f"{path} could not be saved: {error.strerror}.", "unknown")
    return safe


def clear_starts(folder: Path) -> Failure | None:
    """Empty the file of starts, so the next start counts from none."""
    path = folder / STARTS_FILE
    try:
        replace_flushed(path, b"")
    except OSError as error:
        return _failed(f"{path} could not be saved: {error.strerror}.", "unknown")
    return None


def _start_of(line: bytes) -> Start | None:
    words = line.split(b" ")
    if len(words) != 2 or not words[1].isdigit() or not words[0].isascii():
        return None
    at = words[0].decode("ascii")
    pid = int(words[1])
    if not is_time_text(at) or pid < 1:
        return None
    return Start(datetime.fromisoformat(at), pid)


def _failed(message: str, effect: FailureEffect) -> Failure:
    return Failure(kind="unavailable", effect=effect, message=message, source=_SOURCE)
