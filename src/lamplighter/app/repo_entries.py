"""The settings file's repositories, changed one `[[code.repos]]` entry at a time.

The file is yours, so only the one entry changes and every other byte is
kept (`adapters/toml_tables.py`). The new text is read as the service reads
where runs happen before it takes the old file's place, so a repository the
settings would not take is refused and the file stays as it was.
"""

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from lamplighter.adapters import (
    TablePath,
    TomlPlain,
    flush_folder,
    with_entry,
    without_entry,
    write_flushed,
)
from lamplighter.app.config import Place, read_place
from lamplighter.ports import Failure
from lamplighter.ports.owner_records import Repo

REPOS: TablePath = ("code", "repos")
_SOURCE = "repo_entries"


@dataclass(frozen=True, slots=True)
class NotTaken:
    """The settings would not take the change: the line that says why."""

    line: str


def with_repo(text: str, asked: Repo) -> str | Failure:
    """Give the settings text with `asked` saved under its name.

    An entry of that name has its seven keys set from `asked`, and the keys
    a `Repo` does not hold (`protected`, `runner_files`, `env`, `loopback`,
    `record`) keep what the file says. A name with no entry adds one after
    the last, and those keys take the settings' defaults.
    """
    entries = repo_entries(text)
    if isinstance(entries, Failure):
        return entries
    index = _index(entries, asked.name)
    kept = entries[index] if index is not None else {}
    at = len(entries) if index is None else index
    return with_entry(text, REPOS, at, _entry(asked, kept))


def without_repo(text: str, name: str) -> str | None | Failure:
    """Give the settings text with the entry named `name` gone, or None with none."""
    entries = repo_entries(text)
    if isinstance(entries, Failure):
        return entries
    index = _index(entries, name)
    if index is None:
        return None
    return without_entry(text, REPOS, index)


def repo_entries(text: str) -> list[dict[str, Any]] | Failure:
    """Give each `[[code.repos]]` entry as the file writes it, before any default."""
    try:
        plain = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        return _failure(f"The settings file is not TOML that can be read: {error}.")
    code: object = plain.get("code", {})
    listed: object = (
        cast(dict[str, object], code).get("repos", [])
        if isinstance(code, dict)
        else None
    )
    if not isinstance(listed, list) or not all(
        isinstance(entry, dict) for entry in cast(list[object], listed)
    ):
        return _failure("code.repos is not a list of tables.")
    return cast(list[dict[str, Any]], listed)


def write_settings(path: Path, text: str) -> Place | NotTaken | Failure:
    """Make `text` the settings file at `path`, once it reads as a place, and give it.

    The text is written beside the file and forced to the drive, read as
    the service reads its place, and only then renamed over the file. So a
    kill leaves the old file or the new one, and a text the settings would
    not take is never the file. A drive that refuses is `unavailable`.
    """
    fresh = path.with_name(f"{path.name}.new")
    try:
        fresh.unlink(missing_ok=True)
        write_flushed(fresh, text.encode("utf-8"))
    except OSError as error:
        return _drive_failed(path, error)
    try:
        place = read_place(fresh)
    except ValueError as error:
        fresh.unlink(missing_ok=True)
        return NotTaken(str(error))
    try:
        os.replace(fresh, path)
        flush_folder(path.parent)
    except OSError as error:
        return _drive_failed(path, error)
    return place


def _index(entries: list[dict[str, Any]], name: str) -> int | None:
    return next(
        (place for place, entry in enumerate(entries) if entry.get("name") == name),
        None,
    )


def _entry(asked: Repo, kept: Mapping[str, Any]) -> dict[str, TomlPlain]:
    # The keys a `Repo` holds are written from it. A folder that is the one
    # the file names already keeps the file's own words for it, such as a
    # path written with `~/`, so saving a form unchanged changes nothing.
    entry: dict[str, TomlPlain] = {
        key: value for key, value in kept.items() if key not in _HELD_BY_REPO
    }
    written = kept.get("path")
    same_folder = isinstance(written, str) and _folder(written) == _folder(asked.path)
    entry["name"] = asked.name
    entry["path"] = written if same_folder and isinstance(written, str) else asked.path
    entry["default_branch"] = asked.default_branch
    if asked.remote is not None:
        entry["remote"] = asked.remote
    if asked.github is not None:
        entry["github"] = asked.github
    entry["test_command"] = list(asked.test_command)
    entry["test_seconds"] = asked.test_seconds
    return entry


# The keys of an entry a `Repo` holds. A key it holds and leaves out, such
# as a remote taken away, is not written at all.
_HELD_BY_REPO = frozenset(
    {
        "name",
        "path",
        "default_branch",
        "remote",
        "github",
        "test_command",
        "test_seconds",
    }
)


def _folder(written: str) -> Path:
    # As the settings read a folder: `~/` is your home folder.
    return Path(written).expanduser().resolve()


def _drive_failed(path: Path, error: OSError) -> Failure:
    return Failure(
        kind="unavailable",
        effect="unknown",
        message=f"{path} could not be saved: {error.strerror}.",
        source=_SOURCE,
    )


def _failure(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)
