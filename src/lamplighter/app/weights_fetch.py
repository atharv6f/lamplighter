"""`lamplighter models fetch`: download a local model's weights from their source.

The entry's `weights_from` names a Hugging Face repository, a full commit
id and the files to take. Each file is fetched into a partial folder
beside the weights folder, and a file part fetched before is carried on
with a range request. A file kept in large-file storage, as weights are,
is checked against the SHA-256 Hugging Face gives for it, and the whole
folder against the entry's `weights_sha256`, with the hash the start
script checks, so that hash must be the folder's, as `models weights-hash`
gives it for the folder. Only then is the partial folder renamed to the
weights folder, so the start script never sees weights half fetched. A
folder that does not hash to the entry's weights is removed whole.

With no name given, the settings' one model that runs on this Mac is
taken, as the app's set-up asks before it can know the names the settings
give. The plan names it, and the app downloads it by that name.

Every line printed is one JSON object, for the app to read as data. The
last has `ok`, and when it is false, `reason` and `message`.
"""

import json
import shutil
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO, cast

import httpx

from lamplighter.app.model_settings import ModelEntry
from lamplighter.app.weights_hash import file_hash, weights_hash
from lamplighter.app.weights_source import WeightsSource, kept_name
from lamplighter.ports import Clock, Failure, JsonObject, JsonValue

HUB = "https://huggingface.co"
# Room left on the disk beside the weights, so a fetch never fills it.
SPARE_DISK_BYTES = 1_000_000_000
# A progress line at most this often: a 20 GB fetch would otherwise print
# a line for every chunk.
PROGRESS_EVERY_S = 1.0
_OK = 200
_PARTIAL = 206


@dataclass(frozen=True)
class FetchParts:
    """What a fetch is built from. A test gives its own.

    `http` gives a client that follows redirects, since Hugging Face sends
    a file's bytes from its own download hosts. `free_bytes` gives the free
    space of the disk that holds a folder that exists. `memory_bytes` is
    this Mac's memory, and `memory_limit` the most a model's server may
    hold at its peak, from the bake-off's rule.
    """

    http: Callable[[], httpx.AsyncClient]
    clock: Clock
    home: Path
    free_bytes: Callable[[Path], int]
    memory_bytes: int
    memory_limit: Callable[[], int | Failure]
    out: TextIO


@dataclass(frozen=True, slots=True)
class SourceFile:
    """One file at the source: its path there, its size, and its SHA-256 if given."""

    path: str
    size: int
    sha256: str | None


@dataclass(frozen=True, slots=True)
class Stop:
    """Why a fetch stopped: a reason the app reads, and a message for you."""

    reason: str
    message: str


async def plan(
    parts: FetchParts, entries: Sequence[ModelEntry], asked: str | None
) -> int:
    """Say what fetching the entry's weights would take, and fetch nothing.

    With no name asked, the one model that runs on this Mac is planned.
    """
    name = _name(entries, asked)
    if isinstance(name, Stop):
        return _stopped(parts, name)
    found = _source(entries, name)
    if isinstance(found, Stop):
        return _stopped(parts, found)
    source = found[1]
    async with parts.http() as client:
        files = await source_files(client, source)
    if isinstance(files, Stop):
        return _stopped(parts, files)
    limit = parts.memory_limit()
    if isinstance(limit, Failure):
        return _stopped(parts, Stop("no_rule", limit.message))
    total = sum(f.size for f in files)
    folder = source.kept_in(parts.home)
    _say(
        parts,
        {
            "ok": True,
            "name": name,
            "repo": source.repo,
            "revision": source.revision,
            "files": [{"path": f.path, "bytes": f.size} for f in files],
            "bytes": total,
            "free_bytes": parts.free_bytes(_existing(folder)),
            "memory_bytes": parts.memory_bytes,
            "enough": total <= limit,
        },
    )
    return 0


async def fetch(
    parts: FetchParts, entries: Sequence[ModelEntry], asked: str | None
) -> int:
    """Fetch the entry's weights into their folder, checked, or say why not.

    With no name asked, the one model that runs on this Mac is fetched.
    """
    name = _name(entries, asked)
    if isinstance(name, Stop):
        return _stopped(parts, name)
    found = _source(entries, name)
    if isinstance(found, Stop):
        return _stopped(parts, found)
    want, source = found
    folder = source.kept_in(parts.home)
    if folder.exists():
        return _already(parts, folder, want)
    async with parts.http() as client:
        fetched = await _fetched(parts, client, source)
    if isinstance(fetched, Stop):
        return _stopped(parts, fetched)
    whole = weights_hash(fetched)
    if isinstance(whole, Failure):
        return _stopped(parts, Stop("not_read", whole.message))
    if whole != want:
        shutil.rmtree(fetched)
        return _stopped(parts, _mismatch(name, whole))
    fetched.rename(folder)
    _say(parts, {"ok": True, "weights_dir": str(folder), "already": False})
    return 0


async def source_files(
    client: httpx.AsyncClient, source: WeightsSource
) -> tuple[SourceFile, ...] | Stop:
    """Give each file of the source at its revision, in the entry's order."""
    url = f"{HUB}/api/models/{source.repo}/paths-info/{source.revision}"
    try:
        answer = await client.post(url, data={"paths": list(source.files)})
    except httpx.HTTPError as error:
        return Stop("fetch_failed", f"{HUB} could not be reached: {error}.")
    if answer.status_code != _OK:
        return Stop(
            "not_at_source",
            f"{source.repo} at {source.revision} answered {answer.status_code}.",
        )
    try:
        listed = _listed(answer.json())
    except ValueError:
        return Stop("not_at_source", f"{HUB} did not answer with a list of files.")
    files: list[SourceFile] = []
    for path in source.files:
        one = listed.get(path)
        if one is None:
            return Stop("not_at_source", f"{source.repo} has no file {path}.")
        files.append(one)
    return tuple(files)


async def _fetched(
    parts: FetchParts, client: httpx.AsyncClient, source: WeightsSource
) -> Path | Stop:
    # The partial folder, with every file in it whole and checked.
    files = await source_files(client, source)
    if isinstance(files, Stop):
        return files
    partial = _partial(source.kept_in(parts.home))
    left = sum(f.size - _have(partial / kept_name(f.path), f.size) for f in files)
    free = parts.free_bytes(_existing(partial))
    if free < left + SPARE_DISK_BYTES:
        return Stop(
            "no_space",
            f"The fetch needs {left:,} bytes and {SPARE_DISK_BYTES:,} to spare,"
            f" and the disk has {free:,} free.",
        )
    partial.mkdir(parents=True, exist_ok=True)
    progress = _Progress(parts, sum(f.size for f in files))
    for one in files:
        done = await _file_fetched(client, source, one, partial, progress)
        if done is not None:
            return done
    return partial


async def _file_fetched(
    client: httpx.AsyncClient,
    source: WeightsSource,
    one: SourceFile,
    partial: Path,
    progress: "_Progress",
) -> Stop | None:
    path = partial / kept_name(one.path)
    have = _have(path, one.size)
    if have < one.size:
        stopped = await _downloaded(client, source, one, path, have, progress)
        if stopped is not None:
            return stopped
    else:
        progress.add(one, have)
    return _file_checked(one, path)


async def _downloaded(
    client: httpx.AsyncClient,
    source: WeightsSource,
    one: SourceFile,
    path: Path,
    have: int,
    progress: "_Progress",
) -> Stop | None:
    url = f"{HUB}/{source.repo}/resolve/{source.revision}/{one.path}"
    headers = {"Range": f"bytes={have}-"} if have else {}
    try:
        async with client.stream("GET", url, headers=headers) as answer:
            if answer.status_code not in (_OK, _PARTIAL):
                return Stop(
                    "fetch_failed", f"{one.path} answered {answer.status_code}."
                )
            # A server that ignores the range sends the whole file again.
            carried = have if answer.status_code == _PARTIAL else 0
            progress.add(one, carried)
            with path.open("ab" if carried else "wb") as file:
                # Each part is written as it comes. A chunk size would hold
                # bytes back until it filled, and lose them if the
                # connection dropped first.
                async for chunk in answer.aiter_bytes():
                    file.write(chunk)
                    progress.add(one, len(chunk))
    except httpx.HTTPError as error:
        # The part fetched so far stays, and the next fetch carries it on.
        return Stop("fetch_failed", f"{one.path} stopped part way: {error}.")
    except OSError as error:
        return Stop("not_written", f"{path} could not be written: {error.strerror}.")
    return None


def _file_checked(one: SourceFile, path: Path) -> Stop | None:
    # A file of the wrong size or hash is removed, so the next fetch takes
    # it whole again instead of carrying on from a bad part.
    size = path.stat().st_size
    if size != one.size:
        path.unlink()
        return Stop("mismatch", f"{one.path} has {size:,} bytes, not {one.size:,}.")
    if one.sha256 is None:
        return None
    found = file_hash(path)
    if isinstance(found, Failure):
        return Stop("not_read", found.message)
    if found != one.sha256:
        path.unlink()
        return Stop("mismatch", f"{one.path} does not have the source's SHA-256.")
    return None


def _already(parts: FetchParts, folder: Path, want: str) -> int:
    # A folder already there is never written over: it may hold weights
    # you put there yourself.
    found = weights_hash(folder)
    if isinstance(found, Failure):
        return _stopped(parts, Stop("not_read", found.message))
    if found != want:
        return _stopped(
            parts,
            Stop("folder_taken", f"{folder} holds other weights. Move it away first."),
        )
    _say(parts, {"ok": True, "weights_dir": str(folder), "already": True})
    return 0


class _Progress:
    # Counts the bytes in the partial folder, and prints a line at most
    # once a second.

    def __init__(self, parts: FetchParts, total: int) -> None:
        self._parts = parts
        self._total = total
        self._done = 0
        self._file_done: dict[str, int] = {}
        self._told_at: float | None = None

    def add(self, one: SourceFile, count: int) -> None:
        self._done += count
        self._file_done[one.path] = self._file_done.get(one.path, 0) + count
        now = self._parts.clock.monotonic()
        if self._told_at is not None and now - self._told_at < PROGRESS_EVERY_S:
            return
        self._told_at = now
        line: JsonObject = {
            "file": one.path,
            "done_bytes": self._file_done[one.path],
            "of_bytes": one.size,
            "all_done_bytes": self._done,
            "all_bytes": self._total,
        }
        _say(self._parts, {"progress": line})


def _name(entries: Sequence[ModelEntry], asked: str | None) -> str | Stop:
    # The name asked, or the settings' one model that runs on this Mac.
    if asked is not None:
        return asked
    local = [e.name for e in entries if e.local is not None]
    if not local:
        return Stop("no_local_model", "Your settings name no model on this Mac.")
    if len(local) > 1:
        return Stop(
            "several_local_models",
            f"Your settings name {len(local)} models on this Mac: name one.",
        )
    return local[0]


def _source(
    entries: Sequence[ModelEntry], name: str
) -> tuple[str, WeightsSource] | Stop:
    # The entry's weights hash, and where its weights come from.
    entry = next((e for e in entries if e.name == name), None)
    if entry is None:
        return _no_such(name)
    if entry.local is None:
        return Stop("not_local", f"{name} does not run on this Mac.")
    if entry.local.weights is None:
        return Stop("no_source", f"{name} names no weights_from and weights_dir.")
    return entry.local.weights_sha256, entry.local.weights


def _listed(plain: object) -> dict[str, SourceFile]:
    # A file kept in large-file storage carries its SHA-256 as `lfs.oid`.
    # A small file carries only git's own hash, so the folder's hash is
    # what checks it.
    found: dict[str, SourceFile] = {}
    if not isinstance(plain, list):
        return found
    for item in cast(list[object], plain):
        if not isinstance(item, dict):
            continue
        info = cast(dict[str, JsonValue], item)
        path, size, lfs = info.get("path"), info.get("size"), info.get("lfs")
        if info.get("type") != "file" or not isinstance(path, str):
            continue
        if not isinstance(size, int):
            continue
        sha = lfs.get("oid") if isinstance(lfs, dict) else None
        found[path] = SourceFile(path, size, sha if isinstance(sha, str) else None)
    return found


def _partial(folder: Path) -> Path:
    return folder.with_name(folder.name + ".partial")


def _have(path: Path, size: int) -> int:
    # The bytes of a file fetched before. One longer than the file at the
    # source cannot be carried on, so it counts as none.
    if not path.is_file():
        return 0
    have = path.stat().st_size
    return have if have <= size else 0


def _existing(folder: Path) -> Path:
    # The nearest folder that exists, whose disk the weights would go on.
    while not folder.exists():
        folder = folder.parent
    return folder


def _no_such(name: str) -> Stop:
    return Stop("no_such_model", f"The settings have no model entry named {name}.")


def _mismatch(name: str, found: str) -> Stop:
    return Stop(
        "mismatch",
        f"The fetched weights hash to {found}, not the weights_sha256 of {name}."
        " They were removed.",
    )


def _stopped(parts: FetchParts, stop: Stop) -> int:
    _say(parts, {"ok": False, "reason": stop.reason, "message": stop.message})
    return 1


def _say(parts: FetchParts, line: JsonObject) -> None:
    print(json.dumps(line, ensure_ascii=False), file=parts.out, flush=True)
