"""Stored configs as files, one per config, each named by its id and never changed."""

import asyncio
import hashlib
import os
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from lamplighter.adapters.drive import flush_folder, write_flushed
from lamplighter.adapters.private_folder import make_private_folder
from lamplighter.ports import (
    ConfigCheck,
    ConfigStore,
    Failure,
    IdSource,
    JsonObject,
    canonical_json,
    is_config_id,
    read_saved_json,
)

_SOURCE = "config_store"
_ENDING = ".json"
# The ending of a new file before its rename: a kill can leave one behind.
_CUT = ".tmp"


class FileConfigStore(ConfigStore):
    """Each config in `<id>.json` in one folder, as its canonical JSON, mode 0600.

    A put writes a new file with a name of its own, forces it to the drive,
    renames it over `<id>.json` and forces the folder. A rename is whole, so
    a reader takes no lock and a kill leaves the file whole or absent. Two
    processes that put one record race only at the rename, and both put the
    same bytes there. The new file's name holds an id from `ids`, so two
    writers never open one file. A cut write's file ends `.tmp` and is never
    read.
    """

    def __init__(self, folder: Path, refused: ConfigCheck, ids: IdSource) -> None:
        """Keep configs in `folder`, made on the first put. `refused` checks each."""
        self._folder = folder
        self._refused = refused
        self._ids = ids

    async def put(self, record: JsonObject) -> str | Failure:
        """Keep the record unless the check refuses it, and give its id."""
        refused = self._refused(record)
        if refused is not None:
            return refused
        text = canonical_json(record).encode("utf-8")
        config_id = hashlib.sha256(text).hexdigest()
        # Taken here, on the event loop, as an id source need not be safe
        # to call from two threads at once.
        temporary = f"{config_id}{_ENDING}.{self._ids.new_id()}{_CUT}"
        try:
            await asyncio.to_thread(self._write, config_id, text, temporary)
        except OSError as error:
            return self._unusable(error)
        return config_id

    async def get(self, config_id: str) -> JsonObject | Failure:
        """Give the record stored under this id, checked against its id."""
        if not is_config_id(config_id):
            return _not_stored(config_id)
        path = self._folder / f"{config_id}{_ENDING}"
        try:
            data = await asyncio.to_thread(path.read_bytes)
        except FileNotFoundError:
            return _not_stored(config_id)
        except OSError as error:
            return self._unusable(error)
        if hashlib.sha256(data).hexdigest() != config_id:
            return _damaged(path)
        record = read_saved_json(data.decode("utf-8"))
        # The bytes are the canonical text of an object, since they hash to
        # the id of what was put, so only a damaged file reaches this.
        return record if isinstance(record, dict) else _damaged(path)

    async def ids(self) -> Sequence[str] | Failure:
        """Give the id of every config in the folder, leaving out every other file."""
        try:
            names = await asyncio.to_thread(self._names)
        except OSError as error:
            return self._unusable(error)
        return tuple(
            name.removesuffix(_ENDING)
            for name in names
            if name.endswith(_ENDING) and is_config_id(name.removesuffix(_ENDING))
        )

    async def remove_cut_writes(self, before: datetime) -> int | Failure:
        """Remove each `.tmp` file in the folder last changed before `before`."""
        try:
            return await asyncio.to_thread(self._remove_cut, before.timestamp())
        except OSError as error:
            return self._unusable(error)

    def _remove_cut(self, before: float) -> int:
        removed = 0
        for name in self._names():
            if not name.endswith(_CUT):
                continue
            path = self._folder / name
            try:
                if path.lstat().st_mtime < before:
                    path.unlink()
                    removed += 1
            except FileNotFoundError:
                # Another process renamed or removed it first.
                continue
        return removed

    def _write(self, config_id: str, text: bytes, temporary_name: str) -> None:
        final = self._folder / f"{config_id}{_ENDING}"
        try:
            if final.read_bytes() == text:
                # A writer killed after its rename may not have forced the
                # folder, so the name is forced here before it is relied on.
                flush_folder(self._folder)
                return
        except FileNotFoundError:
            pass
        # A file under the name whose bytes differ is a damaged copy, and
        # the rename below puts the right bytes in its place.
        make_private_folder(self._folder)
        temporary = self._folder / temporary_name
        write_flushed(temporary, text)
        os.rename(temporary, final)
        flush_folder(self._folder)

    def _names(self) -> list[str]:
        try:
            return os.listdir(self._folder)
        except FileNotFoundError:
            return []

    def _unusable(self, error: OSError) -> Failure:
        return Failure(
            kind="unavailable",
            effect="none",
            message=f"The configs in {self._folder} cannot be read or written.",
            source=_SOURCE,
            detail={"os_error": error.strerror or str(error)},
        )


def _not_stored(config_id: str) -> Failure:
    return Failure(
        kind="invalid_input",
        effect="none",
        message=f"No config of the id {config_id[:64]!r} is stored.",
        source=_SOURCE,
    )


def _damaged(path: Path) -> Failure:
    return Failure(
        kind="unavailable",
        effect="none",
        message=f"The config file {path} does not hash to its name, so it is not read.",
        source=_SOURCE,
    )
