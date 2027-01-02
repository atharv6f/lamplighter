"""A server's tools as last read, kept in the store while they are not as approved.

The service calls a server only when you open or check it. What it found
then would be gone with its memory, and a server held back for a changed
tool would show as ready after a restart, until you opened it again. So a
read that differs from the approved copy is a file beside that copy, and
the next start takes it up. The file is there only while there is a
change to look at: a read that finds the tools as approved takes it away,
and so does an approval. A run never reads it, as each run checks the
server's tools itself.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from lamplighter.adapters import flush_folder, replace_flushed
from lamplighter.ports import (
    ConnectorServer,
    JsonObject,
    definition_hash,
    json_in_order,
    saved_json,
    utc_text,
    where_to_review,
)

_KEYS = frozenset({"v", "revision", "definitions", "read_at"})


@dataclass(frozen=True)
class LiveRead:
    """A server's live tools as last read: its revision, the ones used, and when."""

    revision: str
    definitions: Mapping[str, JsonObject]
    read_at: datetime


def changed_path(store_dir: str, server: str) -> Path:
    """Give the place of a server's changed tools in the store, beside its copy."""
    return Path(store_dir) / "connectors" / f"{server}.changed.json"


def read_changed(store_dir: str, server: str) -> LiveRead | None:
    """Give the read kept because its tools were not as approved, or None with none.

    The file being there says that something changed. So one that does not
    read is given as a read with no tools, which no approved copy matches:
    the server stays held back until it is read again.
    """
    path = changed_path(store_dir, server)
    try:
        written = datetime.fromtimestamp(path.stat().st_mtime, UTC)
    except FileNotFoundError:
        return None
    try:
        plain = json.loads(path.read_bytes().decode("utf-8"))
        # JSON's reader takes NaN, infinities and lone surrogates, which
        # no hash can hold.
        saved_json(plain)
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        plain = None
    found = _read_of(plain)
    return LiveRead("", {}, written) if found is None else found


def changed_line(store_dir: str, server: ConnectorServer) -> str | None:
    """Give the line that says an approved server waits for you, or None.

    The kept read is compared again, as a kill may leave one behind that
    the approval since then covers.
    """
    kept = read_changed(store_dir, server.name)
    if kept is None:
        return None
    found = {name: definition_hash(tool) for name, tool in kept.definitions.items()}
    if found == server.hashes:
        return None
    return (
        f"{server.name} changed its tools since you approved them. Review it"
        f" {where_to_review(server.name)}"
    )


def keep_changed(store_dir: str, server: str, read: LiveRead | None) -> None:
    """Keep a read whose tools are not as approved, or none when they are.

    A kill leaves the file from before or the new one, whole.
    """
    path = changed_path(store_dir, server)
    if read is None:
        drop_changed(store_dir, server)
        return
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    kept = {
        "v": 1,
        "revision": read.revision,
        "definitions": dict(read.definitions),
        "read_at": utc_text(read.read_at),
    }
    # In order: these may be what you approve next.
    replace_flushed(path, json_in_order(cast(Any, kept)).encode("utf-8"))


def drop_changed(store_dir: str, server: str) -> None:
    """Take a kept read away, where there is one."""
    path = changed_path(store_dir, server)
    try:
        path.unlink()
    except FileNotFoundError:
        return
    flush_folder(path.parent)


def _read_of(plain: object) -> LiveRead | None:
    # The read as saved, or None for anything else.
    if not isinstance(plain, dict) or plain.keys() != _KEYS:
        return None
    saved = cast(dict[str, Any], plain)
    version, revision, definitions = saved["v"], saved["revision"], saved["definitions"]
    if type(version) is not int or version != 1 or not isinstance(revision, str):
        return None
    if not isinstance(definitions, dict):
        return None
    tools = cast(dict[str, Any], definitions)
    if not all(isinstance(tool, dict) for tool in tools.values()):
        return None
    read_at = _moment(saved["read_at"])
    return None if read_at is None else LiveRead(revision, tools, read_at)


def _moment(text: object) -> datetime | None:
    # Only the one form a time is saved in.
    try:
        moment = datetime.fromisoformat(text) if isinstance(text, str) else None
    except ValueError:
        return None
    return moment if moment is not None and utc_text(moment) == text else None
