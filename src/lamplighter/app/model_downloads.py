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
import functools
import json
import logging
import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Never

import httpx

from lamplighter.adapters.model_files import is_first, named, parts_of
from lamplighter.app.hub_files import (
    SourceFile,
    Stop,
    file_fetched,
    file_url,
    no_space,
)
from lamplighter.app.hub_models import model_at
from lamplighter.app.weights_source import is_plain_path, is_repo, kept_name
from lamplighter.ports import Clock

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

    `name` is the path of its first file once it is here. `size_bytes` is
    None until Hugging Face said it. `reason` is why it failed.
    """

    name: str
    label: str
    size_bytes: int | None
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
    repo: str
    file: str
    # The commit the files are taken at, so that a change of the repository
    # half way never mixes two models.
    revision: str | None = None
    files: tuple[SourceFile, ...] = ()
    state: DownloadState = "downloading"
    reason: str | None = None
    task: asyncio.Task[None] | None = None


def _nobody() -> None:
    return None


class ModelDownloads:
    """The models being downloaded, and those downloaded before."""

    def __init__(self, parts: DownloadParts) -> None:
        """Take what downloads need. Nothing is fetched before `run`."""
        self._parts = parts
        self._wanted: dict[Path, _Wanted] = {}
        self._tell: Callable[[], None] = _nobody
        self._told_at: float | None = None
        self._runs = False

    def path_of(self, repo: str, file: str) -> Path | None:
        """Give where a repository's file is kept, or None for no such name."""
        if not is_repo(repo) or not is_plain_path(file):
            return None
        path = self._parts.folder / repo / kept_name(file)
        return path if is_first(path) and not path.name.startswith(".") else None

    def all(self) -> tuple[Download, ...]:
        """Give each download, in the order they were asked for."""
        return tuple(self._shown(path, w) for path, w in self._wanted.items())

    async def run(self, tell: Callable[[], None]) -> Never:
        """Go on with every download until cancelled, and `tell` of each change."""
        self._tell = tell
        for path, wanted in self._noted():
            self._wanted.setdefault(path, wanted)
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

    def begin(self, repo: str, file: str) -> Stop | None:
        """Start a download, or start a failed one again, or say why not.

        One that is on its way, or here, is left as it is.
        """
        path = self.path_of(repo, file)
        if path is None:
            return Stop("not_at_source", f"{repo} has no model file {file}.")
        known = self._wanted.get(path)
        if known is None and path.is_file():
            return None
        if known is not None and known.state != "failed":
            return None
        wanted = _Wanted(repo, file) if known is None else known
        try:
            _write_note(path, wanted)
        except OSError as error:
            return _not_written(path, error)
        self._wanted[path] = wanted
        if self._runs:
            self._start(path)
        self._tell()
        return None

    async def cancel(self, name: str) -> bool:
        """Stop a download and remove what is here of it. Say if there was one."""
        path = Path(name)
        wanted = self._wanted.pop(path, None)
        if wanted is None:
            return False
        if wanted.task is not None:
            wanted.task.cancel()
            await asyncio.wait({wanted.task})
        for file in wanted.files:
            whole = path.with_name(kept_name(file.path))
            whole.unlink(missing_ok=True)
            _part_of(whole).unlink(missing_ok=True)
        _note_of(path).unlink(missing_ok=True)
        self._tidy(path)
        self._tell()
        return True

    def delete(self, name: str) -> bool:
        """Delete a model that is here, and say if there was one.

        Only a model in this folder is deleted, never one another app keeps.
        """
        path = Path(name)
        inside = path.is_relative_to(self._parts.folder) and ".." not in path.parts
        if not inside or not is_first(path) or not path.is_file():
            return False
        for part in parts_of(path):
            part.unlink(missing_ok=True)
        self._tidy(path)
        return True

    def _noted(self) -> Iterator[tuple[Path, _Wanted]]:
        for note in sorted(self._parts.folder.glob(f"*/*/*.gguf{_NOTE}")):
            try:
                wanted = _read_note(note)
            except (ValueError, TypeError, LookupError):
                _log.warning("%s is no note of a download.", note)
                continue
            path = self.path_of(wanted.repo, wanted.file)
            if path is not None:
                yield path, wanted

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
                return
            if wanted.state != "waiting":
                # Said once, however long the network stays away.
                _log.warning("A model's download waits: %s", stopped.message)
                wanted.state = "waiting"
                self._tell()
            await self._parts.clock.sleep(_PAUSE_SECONDS)
        _note_of(path).unlink(missing_ok=True)
        del self._wanted[path]
        self._tell()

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
        if wanted.revision is None:
            model = await model_at(client, wanted.repo, wanted.file)
            if isinstance(model, Stop):
                return model
            wanted.revision, wanted.files = model.revision, model.files
            _write_note(path, wanted)
        left = _size(wanted) - _here(path, wanted)
        full = no_space(left, self._parts.free_bytes(path.parent))
        if full is not None:
            return full
        told = functools.partial(self._more_here, wanted)
        for one in wanted.files:
            whole = path.with_name(kept_name(one.path))
            if whole.is_file():
                continue
            url = file_url(wanted.repo, wanted.revision, one.path)
            stopped = await file_fetched(client, url, one, _part_of(whole), told)
            if stopped is not None:
                return stopped
            _part_of(whole).rename(whole)
        return None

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
            label=named(path)[0],
            size_bytes=None if wanted.revision is None else _size(wanted),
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


def _size(wanted: _Wanted) -> int:
    return sum(file.size for file in wanted.files)


def _here(path: Path, wanted: _Wanted) -> int:
    done = 0
    for file in wanted.files:
        whole = path.with_name(kept_name(file.path))
        for place in (whole, _part_of(whole)):
            with contextlib.suppress(FileNotFoundError):
                done += place.stat().st_size
    return done


def _part_of(whole: Path) -> Path:
    return whole.with_name(whole.name + _PART)


def _note_of(path: Path) -> Path:
    return path.with_name(path.name + _NOTE)


def _write_note(path: Path, wanted: _Wanted) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    note = {
        "repo": wanted.repo,
        "file": wanted.file,
        "revision": wanted.revision,
        "files": [[file.path, file.size, file.sha256] for file in wanted.files],
    }
    fresh = _part_of(_note_of(path))
    fresh.write_text(json.dumps(note), encoding="utf-8")
    os.replace(fresh, _note_of(path))


def _read_note(note: Path) -> _Wanted:
    plain: dict[str, Any] = json.loads(note.read_text(encoding="utf-8"))
    files = tuple(SourceFile(*file) for file in plain["files"])
    return _Wanted(plain["repo"], plain["file"], plain["revision"], files)


def _not_written(path: Path, error: OSError) -> Stop:
    return Stop("not_written", f"{path} could not be written: {error.strerror}.")
