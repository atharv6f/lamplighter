"""The fill of a repository's uv cache, and what a copy's sync leaves to keep out.

Packages reach the Mac only in the fill of a repository's cache, which
runs outside a wall and with the network, and only on the base's tree: a
commit of one of your branches. A copy then syncs offline from a clone of
the cache, as `uv_offline` says.
"""

import hashlib
import os
from collections.abc import Iterable, Mapping
from pathlib import Path

from lamplighter.adapters.own_process import ProcessEnd, run_own
from lamplighter.adapters.uv_offline import UV_SECONDS
from lamplighter.ports import VENV, Failure

# The most lines of uv's output a failure carries.
_LAST_LINES = 20
# The cache's stamp: a hash of the base's files the fill read, when it last
# ended with 0.
STAMP = "inputs.sha256"
LOCK = "uv.lock"
# The files of the base that decide what a fill fetches: the lock, the
# build's requirements, which the lock does not hold, and the Python the
# project asks for. Only the lock must be there.
INPUTS = (LOCK, "pyproject.toml", ".python-version")
_SOURCE = "GitWorkspace"


def stamp_of(inputs: Mapping[str, bytes | None]) -> str:
    """Give the stamp of a cache filled from these files of the base."""
    digest = hashlib.sha256()
    for name in INPUTS:
        found = inputs.get(name)
        # Each file's own hash, so no two sets of files run together; a
        # missing file and an empty one differ.
        marker = b"-" if found is None else b"+" + hashlib.sha256(found).digest()
        digest.update(name.encode() + b"\0" + marker)
    return digest.hexdigest()


def holds(cache: str, stamp: str) -> bool:
    """Say whether the cache was last filled from files with this stamp."""
    try:
        with open(os.path.join(cache, STAMP), encoding="ascii") as written:
            return written.read().strip() == stamp
    except (OSError, UnicodeDecodeError):
        return False


def forget(cache: str) -> None:
    """Take the stamp away, so the next create fills the cache again.

    For a sync that failed from a clone of the cache: the cache may lack
    what the fill could not know it would need, such as a wheel for a
    Python that is new on this Mac.
    """
    Path(cache, STAMP).unlink(missing_ok=True)


async def fill(uv: str, tree: str, cache: str, stamp: str, path: str) -> Failure | None:
    """Fill `cache` with every package the lock in `tree` names, with the network.

    `tree` is an export of the base, in a folder of the harness's own. Its
    `venv` is made beside it, and the stamp is written only once uv ended
    with 0, so a fill cut off is begun again by the next create.
    """
    folder = os.path.dirname(tree)
    env = {
        "PATH": path,
        "HOME": os.path.join(folder, "home"),
        "LC_ALL": "C",
        "UV_CACHE_DIR": cache,
        "UV_PROJECT_ENVIRONMENT": os.path.join(folder, VENV),
        "UV_PYTHON_DOWNLOADS": "never",
    }
    try:
        os.makedirs(env["HOME"], exist_ok=True)
        os.makedirs(cache, exist_ok=True)
    except OSError as error:
        return _unavailable(f"The uv cache's folders cannot be made: {error.strerror}.")
    what = "The fill of the uv cache"
    failed = _failed(
        await run_own(
            (uv, "sync", "--frozen"), env, UV_SECONDS, what, cwd=tree, source=_SOURCE
        ),
        what,
    )
    if failed is not None:
        return failed
    try:
        _write_stamp(cache, stamp)
    except OSError as error:
        return _unavailable(
            f"The uv cache's stamp cannot be written: {error.strerror}."
        )
    return None


def made_in(copy: str, tracked: Iterable[str]) -> list[str]:
    """Give each path on disk in the copy that the head's tree lacks.

    A path inside a new folder is not given: the folder stands for it.
    The copy's own `.git` is the agent's, and never given.
    """
    known = set(tracked)
    found: list[str] = []
    for folder, folders, files in os.walk(copy):
        here = os.path.relpath(folder, copy)
        prefix = "" if here == "." else f"{here}/"
        if not prefix:
            folders[:] = [name for name in folders if name != ".git"]
        new = [name for name in (*folders, *files) if prefix + name not in known]
        found.extend(prefix + name for name in new)
        folders[:] = [name for name in folders if name not in new]
    return sorted(found)


def exclude_lines(paths: Iterable[str]) -> str:
    """Give lines of git's exclude file that each name one path from the top."""
    # A name with a line break cannot be written as one line, so it is
    # left out and shows in a snapshot as a file the copy holds.
    lines = (f"/{_escaped(path)}\n" for path in paths if "\n" not in path)
    return "".join(lines)


def _escaped(path: str) -> str:
    # Each character git's patterns give a meaning is taken as itself.
    plain = "".join(f"\\{c}" if c in "\\*?[]!#" else c for c in path)
    return plain[:-1] + "\\ " if plain.endswith(" ") else plain


def _failed(ran: ProcessEnd | Failure, what: str) -> Failure | None:
    """Give `unavailable` with uv's last lines, for a run that did not end with 0."""
    if isinstance(ran, Failure):
        return ran
    if ran.code == 0:
        return None
    text = (ran.out + ran.err).decode("utf-8", "replace")
    return Failure(
        kind="unavailable",
        effect="none",
        message=f"{what} ended with {ran.code}.",
        source=_SOURCE,
        detail={"output": "\n".join(text.splitlines()[-_LAST_LINES:])},
    )


def _write_stamp(cache: str, stamp: str) -> None:
    part = os.path.join(cache, f"{STAMP}.part")
    with open(part, "w", encoding="ascii") as written:
        written.write(f"{stamp}\n")
        written.flush()
        os.fsync(written.fileno())
    os.replace(part, os.path.join(cache, STAMP))


def _unavailable(message: str) -> Failure:
    return Failure(kind="unavailable", effect="none", message=message, source=_SOURCE)
