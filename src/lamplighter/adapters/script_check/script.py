"""Reads a check's script from the checks folder, with the hash of its bytes."""

import hashlib
from dataclasses import dataclass
from pathlib import Path

MOST_SCRIPT_BYTES = 65_536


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
