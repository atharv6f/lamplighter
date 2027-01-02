"""Writes a new text of the settings file, once it reads as the service reads it.

The new text is read as the service reads where runs happen before it
takes the old file's place, so a change the settings would not take is
refused and the file stays as it was.
"""

from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters import write_flushed
from lamplighter.app.config import Place, read_place
from lamplighter.app.settings_file import replace_settings
from lamplighter.ports import Failure

_SOURCE = "settings_write"


@dataclass(frozen=True, slots=True)
class NotTaken:
    """The settings would not take the change: the line that says why."""

    line: str


def write_settings(path: Path, text: str) -> Place | NotTaken | Failure:
    """Make `text` the settings file at `path`, once it reads as a place, and give it.

    The text is written beside the file and read as the service reads its
    place, and only then is the file replaced. So a kill leaves the old file
    or the new one, and a text the settings would not take is never the file.
    A drive that refuses is `unavailable`.
    """
    fresh = path.with_name(f"{path.name}.new")
    try:
        fresh.unlink(missing_ok=True)
        write_flushed(fresh, text.encode("utf-8"))
    except OSError as error:
        return _drive_failed(path, error)
    try:
        place = read_place(fresh)
    except ValueError as error:
        fresh.unlink(missing_ok=True)
        return NotTaken(str(error))
    try:
        fresh.unlink()
        replace_settings(path, text)
    except OSError as error:
        return _drive_failed(path, error)
    return place


def _drive_failed(path: Path, error: OSError) -> Failure:
    return Failure(
        kind="unavailable",
        effect="unknown",
        message=f"{path} could not be saved: {error.strerror}.",
        source=_SOURCE,
    )
