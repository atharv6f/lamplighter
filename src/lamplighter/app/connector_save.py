"""Your yes to a connector, saved with each new row set to Never, or dropped.

A review and the owner link save a yes the same way. A row new since the
copy you approved before is saved as never used, so a tool the server or your
file adds is never given to a run until you answer for it. A first approval has
no copy to be new against: you wrote every row and were shown each, so
each is saved on. A copy that is there but does not read is no copy you
approved, so every row is new against it.
"""

import hashlib
from collections.abc import Mapping
from typing import Any, cast

from lamplighter.adapters import flush_folder, replace_flushed
from lamplighter.app.connector_approval import ApprovedCopy, copy_path
from lamplighter.app.connector_changed import changed_path, drop_changed
from lamplighter.app.connector_file import (
    FileLimits,
    MappedRow,
    MappingFile,
    read_mapping,
)
from lamplighter.app.connector_switches import (
    read_answers,
    switches_path,
    write_answers,
)
from lamplighter.ports import JsonObject, definition_hash, json_in_order


def rows_before(
    copy: ApprovedCopy | None | str, limits: FileLimits
) -> Mapping[str, MappedRow] | None:
    """Give the rows of the file you approved, by name, or None when none can be read.

    The copy's file is read as your file is read now, so one that no
    longer reads under today's settings has no rows that can be said to
    be the same.
    """
    if not isinstance(copy, ApprovedCopy):
        return None
    mapping = read_mapping(copy.server, copy.file_text.encode("utf-8"), limits)
    if isinstance(mapping, str):
        return None
    return {row.model_name: row for row in mapping.rows}


def rows_new_since(
    copy: ApprovedCopy | None | str, mapping: MappingFile, limits: FileLimits
) -> frozenset[str]:
    """Give the model name of each row an approval now saves off: none on a first."""
    if copy is None:
        return frozenset()
    before = rows_before(copy, limits)
    return frozenset(
        row.model_name
        for row in mapping.rows
        if before is None or row.model_name not in before
    )


def drop_approval(store_dir: str, server: str) -> None:
    """Delete a server's approved copy and what is kept beside it, so none is used.

    The copy goes first: with no copy, no run is given the server, whatever
    a kill leaves of the rest. The next approval is then a first one.
    """
    copy = copy_path(store_dir, server)
    if not copy.parent.is_dir():
        return
    copy.unlink(missing_ok=True)
    switches_path(store_dir, server).unlink(missing_ok=True)
    changed_path(store_dir, server).unlink(missing_ok=True)
    flush_folder(copy.parent)


def save_approval(
    store_dir: str,
    server: str,
    text: bytes,
    revision: str,
    definitions: Mapping[str, JsonObject],
    approved_at: str,
    new_rows: frozenset[str],
) -> str | None:
    """Save the new rows off, then the copy; or give the line that saves nothing.

    The switches go first: a kill between the two leaves the old copy,
    which no longer matches your file, so nothing of the server is used
    until a new yes. A list of switches that does not read saves nothing,
    since a tool you switched off could come back on.
    """
    if new_rows:
        answers = read_answers(store_dir, server)
        if isinstance(answers, str):
            return answers
        write_answers(
            store_dir, server, {**answers, **dict.fromkeys(new_rows, "never")}
        )
    copy = {
        "v": 1,
        "server": server,
        "file_sha256": hashlib.sha256(text).hexdigest(),
        "approved_at": approved_at,
        "revision": revision,
        "file_text": text.decode("utf-8"),
        "definitions": dict(definitions),
        "hashes": {name: definition_hash(tool) for name, tool in definitions.items()},
    }
    path = copy_path(store_dir, server)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # The rename inside is the yes taking effect: a kill before it leaves
    # the old copy, and after it the new one, read whole or not at all.
    # In order: a model is given each tool's fields as the server sent them.
    replace_flushed(path, json_in_order(cast(Any, copy)).encode("utf-8"))
    # A change found before was a change from the old copy.
    drop_changed(store_dir, server)
    return None
