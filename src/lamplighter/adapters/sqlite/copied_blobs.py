"""The blobs a command's copy of the work folder lists, which no row names itself.

A command's undo recipe names its two manifests, so the rows keep those.
The bytes of each file the command could have changed are named only
inside the "before" manifest, so the sweep and an export read it to find
them.
"""

import json
import sqlite3
from typing import Any, cast

from lamplighter.adapters.sqlite.transaction import read
from lamplighter.ports import BlobHandle, BlobStore, Failure, is_hash, read_saved_json

_SOURCE = "retention/sqlite"
_RECIPES = "SELECT undo FROM effects WHERE undo IS NOT NULL"
_STILL_RUNNING = (
    "SELECT DISTINCT session_id FROM effects WHERE state = 'intended'"
    " ORDER BY session_id"
)


async def listed_blobs(
    blobs: BlobStore, recipe: object
) -> tuple[BlobHandle, ...] | Failure:
    """Give every file's blob the "before" manifest of a command's recipe lists.

    Nothing for any other recipe. A manifest the store no longer has, or
    holds damaged, lists nothing: its undo then says it has no copy. Any
    other failure of the store is returned.
    """
    before = _before_of(recipe)
    if before is None:
        return ()
    data = await blobs.get(before)
    if isinstance(data, Failure):
        # The store gives `fatal` for a blob that is missing or damaged.
        return () if data.kind == "fatal" else data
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
        listed = await listed_blobs(blobs, read_saved_json(text))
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


def handle_of(value: object) -> BlobHandle | None:
    """Give the blob handle a saved value is, or None for any other value."""
    if not isinstance(value, dict):
        return None
    fields = cast(dict[str, Any], value)
    sha256, size, media_type = (
        fields.get("sha256"),
        fields.get("size"),
        fields.get("media_type"),
    )
    if not (
        isinstance(sha256, str)
        and is_hash(sha256)
        and type(size) is int
        and isinstance(media_type, str)
    ):
        return None
    return BlobHandle(sha256, size, media_type)
