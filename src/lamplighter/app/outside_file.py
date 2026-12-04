"""Keeps a copy of the outside set's file in the screen's folder, named by its hash."""

import hashlib
import os
from pathlib import Path

from lamplighter.adapters import flush_folder, write_flushed
from lamplighter.core import read_outside
from lamplighter.ports import Failure

_SOURCE = "screen outside"


def add_outside(source: Path, folder: Path) -> str | Failure:
    """Copy the file at `source` to `folder/<sha256>.jsonl`, and give the hash.

    A file the dataset could not read is refused, so a mark never names
    one. The copy is written whole under another name, forced to the drive
    and renamed, so a kill leaves the copy whole or absent. A file whose
    copy is there already is left as it is.
    """
    try:
        data = source.read_bytes()
    except OSError as error:
        return _refused(f"The file {source} could not be read: {error.strerror}.")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return _refused(f"The file {source} is not UTF-8.")
    bodies = read_outside(text)
    if isinstance(bodies, Failure):
        return bodies
    sha256 = hashlib.sha256(data).hexdigest()
    kept = folder / f"{sha256}.jsonl"
    if kept.is_file():
        return sha256
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    fresh = folder / f".{sha256}.tmp"
    fresh.unlink(missing_ok=True)
    write_flushed(fresh, data)
    os.replace(fresh, kept)
    flush_folder(folder)
    return sha256


def _refused(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)
