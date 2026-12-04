"""Writes a screen dataset's folder whole, and checks one already written.

A folder is written as `<id>.tmp/` and renamed to `<id>/`, so a kill
leaves either a `.tmp` folder or a whole dataset that no row names yet.
The next build removes both.
"""

import hashlib
import json
import os
from pathlib import Path
from typing import cast

from lamplighter.adapters import flush_folder, write_flushed
from lamplighter.core import Built, dataset_id
from lamplighter.ports import Failure, JsonObject, canonical_json

MANIFEST = "manifest.json"
_SOURCE = "screen dataset"


def write_dataset(built: Built, datasets: Path) -> Path:
    """Write the dataset's files and manifest, flushed, and rename the folder in."""
    datasets.mkdir(mode=0o700, parents=True, exist_ok=True)
    making = datasets / f"{built.dataset_id}.tmp"
    making.mkdir(mode=0o700)
    for name, text in sorted(built.files.items()):
        write_flushed(making / name, text.encode("utf-8"))
    write_flushed(making / MANIFEST, (canonical_json(built.manifest) + "\n").encode())
    flush_folder(making)
    whole = datasets / built.dataset_id
    os.rename(making, whole)
    flush_folder(datasets)
    return whole


def whole_manifest(folder: Path) -> JsonObject | Failure:
    """Give a written dataset's manifest, once its id and every file's hash match.

    The id is the hash of the manifest, and the manifest holds each file's
    hash, so a folder that passes holds the very files its id names.
    """
    try:
        plain = cast(object, json.loads((folder / MANIFEST).read_text("utf-8")))
    except (OSError, ValueError) as error:
        return _failed(f"The manifest of {folder.name} cannot be read: {error}.")
    if not isinstance(plain, dict):
        return _failed(f"The manifest of {folder.name} is not an object.")
    manifest = cast(JsonObject, plain)
    if dataset_id(manifest) != folder.name:
        return _failed(f"The manifest of {folder.name} does not hash to its name.")
    files = manifest.get("files")
    for name, wanted in (files if isinstance(files, dict) else {}).items():
        try:
            found = hashlib.sha256((folder / name).read_bytes()).hexdigest()
        except OSError as error:
            return _failed(f"The file {name} of {folder.name} cannot be read: {error}.")
        if found != wanted:
            return _failed(f"The file {name} of {folder.name} has changed.")
    return manifest


def _failed(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)
