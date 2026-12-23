"""Fetches one file of a Hugging Face repository, carried on and checked.

A part fetched before is carried on with a range request. A file kept in
large-file storage, as weights are, is checked against the SHA-256 that
Hugging Face gives for it.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import httpx

from lamplighter.app.weights_hash import file_hash
from lamplighter.ports import Failure, JsonValue

HUB = "https://huggingface.co"
# Room left on the disk beside the weights, so a fetch never fills it.
SPARE_DISK_BYTES = 1_000_000_000
OK = 200
_PARTIAL = 206
_NOT_LET_IN = (401, 403)
_BUSY = 429
_SERVER_ERRORS = 500


@dataclass(frozen=True, slots=True)
class SourceFile:
    """One file at the source: its path there, its size, and its SHA-256 if given."""

    path: str
    size: int
    sha256: str | None


@dataclass(frozen=True, slots=True)
class Stop:
    """Why a fetch stopped: a reason the app reads, and a message for you.

    `passing` says that the same fetch may well go on later by itself, as
    after a lost connection.
    """

    reason: str
    message: str
    passing: bool = False


# Told of each file and how many more of its bytes are here.
type Told = Callable[[SourceFile, int], None]


async def file_fetched(
    client: httpx.AsyncClient, url: str, one: SourceFile, path: Path, told: Told
) -> Stop | None:
    """Fetch the file at `url` to `path` whole, or say why not.

    What `path` holds already is kept and carried on. A file that is not
    the source's in the end is removed, so the next fetch takes it whole.
    """
    have = bytes_here(path, one.size)
    if have < one.size:
        stopped = await _downloaded(client, url, one, path, told)
        if stopped is not None:
            return stopped
    else:
        told(one, have)
    # The hash of 20 GB takes a while, and this may run beside a chat.
    return await asyncio.to_thread(_checked, one, path)


def bytes_here(path: Path, size: int) -> int:
    """Give how many bytes of a file of this size were fetched to `path` before.

    One longer than the file at the source cannot be carried on, so it
    counts as none.
    """
    if not path.is_file():
        return 0
    have = path.stat().st_size
    return have if have <= size else 0


def no_space(left: int, free: int) -> Stop | None:
    """Give the stop of a fetch whose `left` bytes the disk has no room for, or None."""
    if free >= left + SPARE_DISK_BYTES:
        return None
    return Stop(
        "no_space",
        f"The fetch needs {left:,} bytes and {SPARE_DISK_BYTES:,} to spare,"
        f" and the disk has {free:,} free.",
    )


def file_url(repo: str, revision: str, path: str) -> str:
    """Give where a file of the repository is fetched from."""
    return f"{HUB}/{repo}/resolve/{revision}/{path}"


def files_listed(plain: object) -> dict[str, SourceFile]:
    """Read the files of a repository as Hugging Face lists them, by their path."""
    # A file kept in large-file storage carries its SHA-256 as `lfs.oid`.
    # A small file carries only git's own hash.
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


def unreachable(error: httpx.HTTPError) -> Stop:
    """Give the stop of a call that Hugging Face never answered."""
    return Stop("fetch_failed", f"{HUB} could not be reached: {error}.", passing=True)


def refused(what: str, status: int) -> Stop:
    """Give the stop of a call for `what` that was answered with an error."""
    passing = status == _BUSY or status >= _SERVER_ERRORS
    reason = "fetch_failed" if passing else "not_at_source"
    return Stop(reason, f"{what} answered {status}.", passing)


async def _downloaded(
    client: httpx.AsyncClient, url: str, one: SourceFile, path: Path, told: Told
) -> Stop | None:
    have = bytes_here(path, one.size)
    headers = {"Range": f"bytes={have}-"} if have else {}
    try:
        async with client.stream("GET", url, headers=headers) as answer:
            if answer.status_code in _NOT_LET_IN:
                return Stop(
                    "needs_account",
                    f"{one.path} is only given to accounts its owner lets in.",
                )
            if answer.status_code not in (OK, _PARTIAL):
                return refused(one.path, answer.status_code)
            # A server that ignores the range sends the whole file again.
            carried = have if answer.status_code == _PARTIAL else 0
            told(one, carried)
            with path.open("ab" if carried else "wb") as file:
                # Each part is written as it comes. A chunk size would hold
                # bytes back until it filled, and lose them if the
                # connection dropped first.
                async for chunk in answer.aiter_bytes():
                    file.write(chunk)
                    told(one, len(chunk))
    except httpx.HTTPError as error:
        # The part fetched so far stays, and the next fetch carries it on.
        message = f"{one.path} stopped part way: {error}."
        return Stop("fetch_failed", message, passing=True)
    except OSError as error:
        return Stop("not_written", f"{path} could not be written: {error.strerror}.")
    return None


def _checked(one: SourceFile, path: Path) -> Stop | None:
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
