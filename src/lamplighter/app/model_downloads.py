"""Downloads models from Hugging Face, and goes on by itself until each is here.

A model may take hours, over which a laptop sleeps, loses its network and
restarts. So what is wanted is kept in a note beside the files, and a
download that was cut off goes on from where it stopped: after a while
when the network failed, and at the service's next start.

A model's files are kept under the owner and the name of its repository.
Each has `.part` at the end of its name until it is whole and checked, so
nothing takes half a model for one.
"""

import asyncio
import contextlib
import dataclasses
import functools
import json
import logging
import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Never

import httpx

from lamplighter.adapters.model_files import (
    is_beside,
    is_first,
    is_projector,
    parts_of,
)
from lamplighter.app.hub_files import (
    SourceFile,
    Stop,
    file_fetched,
    file_url,
    no_space,
)
from lamplighter.app.hub_models import HubModel
from lamplighter.app.weights_source import is_plain_path, is_repo, kept_name
from lamplighter.ports import Clock, FoundModel

type DownloadState = Literal["downloading", "waiting", "failed"]

_log = logging.getLogger(__name__)
_PART = ".part"
_NOTE = ".json"
# How long after a lost connection the download goes on.
_PAUSE_SECONDS = 15.0
# How often those who watch are told that more of a model is here.
_TELL_SECONDS = 1.0


@dataclass(frozen=True, slots=True)
class DownloadParts:
    """What downloads are built from. A test gives its own.

    `http` gives a client that follows redirects, since Hugging Face sends
    a file's bytes from its own download hosts. `folder` is where the
    models are kept, and `free_bytes` gives the free space of its disk.
    """

    http: Callable[[], httpx.AsyncClient]
    clock: Clock
    folder: Path
    free_bytes: Callable[[Path], int]


@dataclass(frozen=True, slots=True)
class Download:
    """A model that is on its way, or whose download failed.

    `name` is the path of its first file once it is here, and `file` its path
    in `repo`. `reason` is why it failed.
    """

    name: str
    repo: str
    file: str
    label: str
    size_bytes: int
    done_bytes: int
    state: DownloadState
    reason: str | None


@dataclass(frozen=True)
class ModelHub:
    """What the link's calls about models on Hugging Face work on.

    `http` gives a client that reaches it, and `memory_bytes` is the Mac's
    memory, which a model has to fit.
    """

    http: Callable[[], httpx.AsyncClient]
    downloads: "ModelDownloads"
    memory_bytes: int


@dataclass(slots=True)
class _Wanted:
    # It names the commit its files are taken at, so that a change of the
    # repository half way never mixes two models.
    model: HubModel
    state: DownloadState = "downloading"
    reason: str | None = None
    task: asyncio.Task[None] | None = None


def _nobody() -> None:
    return None


def _nothing_waits(name: str) -> None:
    del name


class ModelDownloads:
    """The models being downloaded, and those downloaded before."""

    def __init__(self, parts: DownloadParts) -> None:
        """Take what downloads need, and the notes of those cut off before.

        Nothing is fetched before `run`.
        """
        self._parts = parts
        self._wanted = {path: _Wanted(model) for path, model in self._noted()}
        self._tell: Callable[[], None] = _nobody
        self._arrived: Callable[[str], None] = _nothing_waits
        self._over: Callable[[], None] = _nobody
        self._told_at: float | None = None
        self._runs = False
        # Two sizes of one model see images with the same file, and only one
        # of them may be writing it.
        self._projector_turn = asyncio.Lock()

    def path_of(self, repo: str, file: str) -> Path | None:
        """Give where a repository's file is kept, or None for no such name."""
        if not is_repo(repo) or not is_plain_path(file):
            return None
        path = self._parts.folder / repo / kept_name(file)
        return path if is_first(path) and not path.name.startswith(".") else None

    def is_whole(self, path: Path) -> bool:
        """Say whether a model is here with all its files.

        The first of several files is whole hours before the last one is.
        """
        return path not in self._wanted and all(p.is_file() for p in parts_of(path))

    def has_room_for(self, model: HubModel) -> bool:
        """Say whether the disk has room for what is not here of a model yet.

        A download looks for itself too, since the disk may fill meanwhile.
        """
        path = self.path_of(model.repo, model.files[0].path)
        if path is None or self.is_whole(path):
            return True
        left = model.size_bytes - _here(path, _Wanted(model))
        there = next(folder for folder in path.parents if folder.is_dir())
        return no_space(left, self._parts.free_bytes(there)) is None

    def all(self) -> tuple[Download, ...]:
        """Give each download, in the order they were asked for."""
        return tuple(self._shown(path, w) for path, w in self._wanted.items())

    def coming(self) -> tuple[FoundModel, ...]:
        """Give the models on their way, each as it will be found once here."""
        return tuple(
            FoundModel(
                name=str(path),
                label=wanted.model.label,
                size_bytes=wanted.model.size_bytes,
                window=wanted.model.window,
                tools=wanted.model.tools,
                on_this_mac=True,
                images=wanted.model.projector is not None,
                table_bytes=wanted.model.table_bytes,
            )
            for path, wanted in self._wanted.items()
            if wanted.state != "failed"
        )

    async def run(
        self,
        tell: Callable[[], None],
        arrived: Callable[[str], None] = _nothing_waits,
        over: Callable[[], None] = _nobody,
    ) -> Never:
        """Go on with every download until cancelled, and `tell` of each change.

        `arrived` is given the path of each model once it is here. `over` is
        called once a model is no longer on its way, whether it is here, its
        download failed or you cancelled it.
        """
        self._tell, self._arrived, self._over = tell, arrived, over
        self._runs = True
        try:
            for path in self._wanted:
                self._start(path)
            while True:
                await asyncio.Event().wait()
        finally:
            self._runs = False
            for wanted in self._wanted.values():
                if wanted.task is not None:
                    wanted.task.cancel()

    def begin(self, model: HubModel) -> Stop | None:
        """Start a download, or start a failed one again, or say why not.

        One that is on its way, or here, is left as it is.
        """
        file = model.files[0].path
        path = self.path_of(model.repo, file)
        if path is None:
            return Stop("not_at_source", f"{model.repo} has no model file {file}.")
        known = self._wanted.get(path)
        if known is None and self.is_whole(path):
            return None
        if known is not None and known.state != "failed":
            return None
        wanted = _Wanted(model) if known is None else known
        try:
            _write_note(path, wanted.model)
        except OSError as error:
            return _not_written(path, error)
        self._wanted[path] = wanted
        if self._runs:
            self._start(path)
        self._tell()
        return None

    def cancel(self, name: str) -> bool:
        """Stop a download and remove what is here of it. Say if there was one."""
        path = Path(name)
        wanted = self._wanted.pop(path, None)
        if wanted is None:
            return False
        if wanted.task is not None:
            wanted.task.cancel()
        for file in wanted.model.files:
            whole = path.with_name(kept_name(file.path))
            whole.unlink(missing_ok=True)
            _part_of(whole).unlink(missing_ok=True)
        self._let_go_of_projector(path)
        _note_of(path).unlink(missing_ok=True)
        self._tidy(path)
        self._tell()
        self._over()
        return True

    def holds(self, name: str) -> bool:
        """Say whether a model is here, in the folder of what was downloaded."""
        path = Path(name)
        inside = path.is_relative_to(self._parts.folder) and ".." not in path.parts
        return inside and is_first(path) and path.is_file()

    def delete(self, name: str) -> bool:
        """Delete a model that is here, and say if there was one.

        Only a model in this folder is deleted, never one another app keeps.
        """
        if not self.holds(name):
            return False
        path = Path(name)
        for part in parts_of(path):
            part.unlink(missing_ok=True)
        self._let_go_of_projector(path)
        self._tidy(path)
        return True

    def _let_go_of_projector(self, path: Path) -> None:
        """Remove what a deleted model saw with, unless another size needs it."""
        folder = path.parent
        if any(other.parent == folder for other in self._wanted):
            return
        here = tuple(folder.iterdir()) if folder.is_dir() else ()
        if any(is_first(file) and not is_beside(file) for file in here):
            return
        for file in here:
            if is_projector(Path(file.name.removesuffix(_PART))):
                file.unlink()

    def _noted(self) -> Iterator[tuple[Path, HubModel]]:
        for note in sorted(self._parts.folder.glob(f"*/*/*.gguf{_NOTE}")):
            try:
                model = _read_note(note)
                path = self.path_of(model.repo, model.files[0].path)
            except (ValueError, TypeError, LookupError):
                _log.warning("%s is no note of a download.", note)
                continue
            if path is not None:
                yield path, model

    def _start(self, path: Path) -> None:
        wanted = self._wanted[path]
        wanted.state, wanted.reason = "downloading", None
        wanted.task = asyncio.ensure_future(self._carried(path, wanted))

    async def _carried(self, path: Path, wanted: _Wanted) -> None:
        while (stopped := await self._tried(path, wanted)) is not None:
            if not stopped.passing:
                _log.warning("A model's download failed: %s", stopped.message)
                wanted.state, wanted.reason = "failed", stopped.reason
                self._tell()
                self._over()
                return
            if wanted.state != "waiting":
                # Said once, however long the network stays away.
                _log.warning("A model's download waits: %s", stopped.message)
                wanted.state = "waiting"
                self._tell()
            await self._parts.clock.sleep(_PAUSE_SECONDS)
        # Before the note goes, so a kill between the two only says it again.
        self._arrived(str(path))
        _note_of(path).unlink(missing_ok=True)
        del self._wanted[path]
        self._tell()
        self._over()

    async def _tried(self, path: Path, wanted: _Wanted) -> Stop | None:
        try:
            async with self._parts.http() as client:
                return await self._fetched(client, path, wanted)
        except OSError as error:
            return _not_written(path, error)
        except Exception:
            # A bug here must not end the service, and the chats with it.
            _log.exception("A model's download met a fault.")
            return Stop("fault", "The download met a fault.")

    async def _fetched(
        self, client: httpx.AsyncClient, path: Path, wanted: _Wanted
    ) -> Stop | None:
        model = wanted.model
        left = model.size_bytes - _here(path, wanted)
        full = no_space(left, self._parts.free_bytes(path.parent))
        if full is not None:
            return full
        for one in model.wanted:
            alone = one is model.projector
            turn = self._projector_turn if alone else contextlib.nullcontext()
            async with turn:
                stopped = await self._one_fetched(client, path, wanted, one)
            if stopped is not None:
                return stopped
        return None

    async def _one_fetched(
        self, client: httpx.AsyncClient, path: Path, wanted: _Wanted, one: SourceFile
    ) -> Stop | None:
        whole = path.with_name(kept_name(one.path))
        if whole.is_file():
            return None
        url = file_url(wanted.model.repo, wanted.model.revision, one.path)
        told = functools.partial(self._more_here, wanted)
        stopped = await file_fetched(client, url, one, _part_of(whole), told)
        if stopped is None:
            _part_of(whole).rename(whole)
        return stopped

    def _more_here(self, wanted: _Wanted, one: SourceFile, count: int) -> None:
        del one, count
        wanted.state = "downloading"
        now = self._parts.clock.monotonic()
        if self._told_at is None or now - self._told_at >= _TELL_SECONDS:
            self._told_at = now
            self._tell()

    def _shown(self, path: Path, wanted: _Wanted) -> Download:
        return Download(
            name=str(path),
            repo=wanted.model.repo,
            file=wanted.model.files[0].path,
            label=wanted.model.label,
            size_bytes=wanted.model.size_bytes,
            done_bytes=_here(path, wanted),
            state=wanted.state,
            reason=wanted.reason,
        )

    def _tidy(self, path: Path) -> None:
        """Remove the folders this left empty, and no other."""
        for folder in path.parents:
            if folder == self._parts.folder:
                return
            with contextlib.suppress(OSError):
                folder.rmdir()


def _here(path: Path, wanted: _Wanted) -> int:
    done = 0
    for file in wanted.model.wanted:
        whole = path.with_name(kept_name(file.path))
        for place in (whole, _part_of(whole)):
            with contextlib.suppress(FileNotFoundError, NotADirectoryError):
                done += place.stat().st_size
    return done


def _part_of(whole: Path) -> Path:
    return whole.with_name(whole.name + _PART)


def _note_of(path: Path) -> Path:
    return path.with_name(path.name + _NOTE)


def _write_note(path: Path, model: HubModel) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fresh = _part_of(_note_of(path))
    fresh.write_text(json.dumps(dataclasses.asdict(model)), encoding="utf-8")
    os.replace(fresh, _note_of(path))


def _read_note(note: Path) -> HubModel:
    plain: dict[str, Any] = json.loads(note.read_text(encoding="utf-8"))
    files = tuple(SourceFile(**file) for file in plain.pop("files"))
    # A note written before images could be read has none.
    seen_with = plain.pop("projector", None)
    projector = None if seen_with is None else SourceFile(**seen_with)
    return HubModel(files=files, projector=projector, **plain)


def _not_written(path: Path, error: OSError) -> Stop:
    return Stop("not_written", f"{path} could not be written: {error.strerror}.")
