"""Reads and writes a check's script in the checks folder, with its bytes' hash."""

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters.drive import flush_folder, write_flushed
from lamplighter.ports import MOST_SCRIPT_BYTES


@dataclass(frozen=True, slots=True)
class Script:
    """A check's text, and the SHA-256 of the bytes it was read from."""

    text: str
    hash: str


def script_path(checks_dir: Path, name: str) -> Path:
    """Give where the script of the check `name` lives."""
    return checks_dir / f"{name}.sh"


def read_script(checks_dir: Path, name: str) -> Script | str:
    """Give the check's script, or why it cannot run, as a sentence.

    It cannot run when the file is missing or cannot be read, is larger
    than 64 KiB, or is not UTF-8 text.
    """
    try:
        with script_path(checks_dir, name).open("rb") as file:
            data = file.read(MOST_SCRIPT_BYTES + 1)
    except (FileNotFoundError, NotADirectoryError):
        return f"The check {name} is not there."
    except OSError as error:
        return f"The check {name} could not be read: {error.strerror}."
    if len(data) > MOST_SCRIPT_BYTES:
        return f"The check {name} is larger than 64 KiB."
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return f"The check {name} is not UTF-8 text."
    return Script(text, hashlib.sha256(data).hexdigest())


def write_script(checks_dir: Path, name: str, data: bytes) -> None:
    """Write the check's script, whole or not at all, over any before it.

    It is written beside as a new file, forced to the drive, and renamed
    into place. Raises OSError when the drive refuses.
    """
    checks_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = script_path(checks_dir, name)
    new = path.with_name(f".{path.name}.new")
    write_flushed(new, data, os.O_TRUNC)
    os.replace(new, path)
    flush_folder(checks_dir)
