"""`lamplighter models add`: put a model file you have among the downloaded models.

The app runs this with the file you picked, so it prints one line of JSON
(`app/json_line.py`), and its words for a person go to standard error.

The command does this and not the service, because macOS lets the app and
what it runs read a file you picked, wherever it is. The service may be
kept out of your Downloads folder.

The file gets a second name in the folder of downloaded models. That takes
no time and no room, and the model stays when the first name is deleted. A
file on another disk has to be copied.
"""

import contextlib
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from lamplighter.adapters.model_files import is_first, model_file, parts_of
from lamplighter.app.app_models import unfit
from lamplighter.app.hub_files import no_space
from lamplighter.app.json_line import failed, worked

# A repository on Hugging Face cannot have a space in its owner's name, so
# no download is ever kept in this folder.
_ADDED = "Added files"
_PART = ".part"
# So much is copied between two looks at whether the app stopped it.
_CHUNK_BYTES = 8 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class FileAddParts:
    """What adding a file is built from. A test gives its own.

    `folder` is where downloaded models are kept. `link` gives a file a second
    name, and raises an OSError where it cannot, as from one disk to another.
    `free_bytes` gives the free space of a folder's disk.
    """

    folder: Path
    link: Callable[[Path, Path], None]
    free_bytes: Callable[[Path], int]
    memory_bytes: int
    out: TextIO
    say: Callable[[str], None]


def add_model_file(parts: FileAddParts, file: Path) -> int:
    """Add the model whose first file this is, and give the exit code.

    The line's `name` is the path of the model's file among the others.
    """
    if file.suffix.lower() == ".gguf" and not is_first(file):
        return _refused(parts, "not_first", "Pick the first file of that model.")
    if not all(part.is_file() for part in parts_of(file)):
        return _refused(parts, "part_missing", "A file of that model is missing.")
    model = model_file(file)
    if model is None:
        return _refused(parts, "not_a_model", "That file is no chat model.")
    why = unfit("lamplighter", model, parts.memory_bytes)
    if why is not None:
        return _refused(parts, why, "That model can't be used on this Mac.")
    kept = parts.folder / _ADDED / file.stem / file.name
    try:
        if _is_another(file, kept):
            return _refused(parts, "name_taken", f"Another model is {kept} already.")
        full = _added(parts, file, kept.parent)
    except OSError as error:
        return _refused(parts, "disk", f"{kept} was not written: {error.strerror}.")
    if full is not None:
        return _refused(parts, "no_space", full)
    parts.out.write(worked({"name": str(kept)}))
    return 0


def _is_another(first: Path, kept: Path) -> bool:
    """Say whether what was added under this name before is another model."""
    return any(
        there.exists() and there.stat().st_size != file.stat().st_size
        for file, there in zip(parts_of(first), parts_of(kept), strict=True)
    )


def _added(parts: FileAddParts, first: Path, folder: Path) -> str | None:
    """Put each of the model's files in the folder, or say why there is no room.

    A file that is there already stays as it is. When not every file could be
    added, those that were are taken out again.
    """
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    new = [file for file in parts_of(first) if not (folder / file.name).exists()]
    done = False
    try:
        for file in new:
            full = _put(parts, file, folder / file.name)
            if full is not None:
                return full
        done = True
        return None
    finally:
        # The app stopping the command ends up here too.
        if not done:
            for file in new:
                (folder / file.name).unlink(missing_ok=True)
            with contextlib.suppress(OSError):
                folder.rmdir()


def _put(parts: FileAddParts, file: Path, kept: Path) -> str | None:
    # A link in Hugging Face's cache leads to the file itself.
    real = file.resolve()
    try:
        parts.link(real, kept)
    except OSError:
        full = no_space(real.stat().st_size, parts.free_bytes(kept.parent))
        if full is not None:
            return full.message
        _copied(real, kept)
    return None


def _copied(file: Path, kept: Path) -> None:
    # Half a model must never be found as one, so it has its name only once
    # it is whole. A copy cut off by a crash is written over by the next.
    half = kept.with_name(kept.name + _PART)
    try:
        with file.open("rb") as source, half.open("wb") as target:
            shutil.copyfileobj(source, target, _CHUNK_BYTES)
        half.rename(kept)
    finally:
        half.unlink(missing_ok=True)


def _refused(parts: FileAddParts, reason: str, message: str) -> int:
    parts.say(message)
    parts.out.write(failed(reason, message))
    return 1
