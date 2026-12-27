"""The blobs a command's copy of the work folder lists, which no row names itself.

A command's undo recipe names its two manifests, so the rows keep those.
The bytes of each file the command could have changed are named only
inside the "before" manifest, so the sweep and an export read it to find
them.
"""

import json
import sqlite3
from typing import Any, cast

from lamplighter.adapters.sqlite.errors import damaged
from lamplighter.adapters.sqlite.saved_handle import handle_of
from lamplighter.adapters.sqlite.transaction import read
from lamplighter.ports import (
    BlobHandle,
    BlobStore,
    Failure,
    is_blob_damage,
    read_saved_json,
)

_SOURCE = "retention/sqlite"
# A deleted chat can come back, so its commands' copies are kept with it.
_RECIPES = (
    "SELECT undo FROM effects WHERE undo IS NOT NULL"
    " UNION ALL SELECT json_extract(row, '$.undo') FROM deleted_rows"
    " WHERE from_table = 'effects' AND json_extract(row, '$.undo') IS NOT NULL"
)
_STILL_RUNNING = (
    "SELECT DISTINCT session_id FROM effects WHERE state = 'intended'"
    " ORDER BY session_id"
)


async def listed_blobs(
    blobs: BlobStore, recipe: object
) -> tuple[BlobHandle, ...] | Failure:
    """Give every file's blob the "before" manifest of a command's recipe lists.

    Nothing for any other recipe. A manifest the store no longer has, or
    holds damaged, lists nothing, as there is no copy left to keep. Any
    other failure of the store is returned, since it may pass and the
    manifest's files are still needed.
    """
    before = _before_of(recipe)
    if before is None:
        return ()
    data = await blobs.get(before)
    if isinstance(data, Failure):
        return () if is_blob_damage(data) else data
    # The store checked the bytes against the handle, so they are the
    # manifest the command saved.
    entries: dict[str, Any] = json.loads(data)["entries"]
    found: list[BlobHandle] = []
    for entry in entries.values():
        handle = handle_of(cast(dict[str, Any], entry).get("blob"))
        if handle is not None:
            found.append(handle)
    return tuple(found)


async def hashes_in_copies(
    connection: sqlite3.Connection, blobs: BlobStore
) -> frozenset[str] | Failure:
    """Give the hash of every blob that a saved command's copy lists."""
    recipes = read(
        connection, _SOURCE, lambda c: [text for (text,) in c.execute(_RECIPES)]
    )
    if isinstance(recipes, Failure):
        return recipes
    found: set[str] = set()
    for text in recipes:
        try:
            recipe = read_saved_json(text)
        except ValueError:
            return damaged("A saved undo recipe is not JSON.", _SOURCE)
        listed = await listed_blobs(blobs, recipe)
        if isinstance(listed, Failure):
            return listed
        found.update(handle.sha256 for handle in listed)
    return frozenset(found)


def sessions_running(connection: sqlite3.Connection) -> tuple[str, ...] | Failure:
    """Give each session with an effect begun and not yet finished, by id.

    A command puts its copy's blobs before it runs, and a row names them
    only when it is finished, which can be more than the hour the store
    keeps a blob that nothing names. A session cut off part way keeps its
    row begun until its next chat settles it.
    """
    return read(
        connection,
        _SOURCE,
        lambda c: tuple(session for (session,) in c.execute(_STILL_RUNNING)),
    )


def _before_of(recipe: object) -> BlobHandle | None:
    if not isinstance(recipe, dict):
        return None
    fields = cast(dict[str, Any], recipe)
    if fields.get("kind") != "restore_tree":
        return None
    return handle_of(fields.get("before"))
