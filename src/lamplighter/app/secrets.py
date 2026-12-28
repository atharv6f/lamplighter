"""The `secrets` commands, and the lines that tell you where the key is read."""

import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

from lamplighter.adapters.responses import CHATGPT
from lamplighter.ports import Clock, Failure, SecretStore

KEY_NAME = "anthropic"
ENV_KEY = "ANTHROPIC_API_KEY"
# `-w` comes last, so the key is typed at its prompt and is in no shell
# history or process list.
_ADD_KEY = "security add-generic-password -U -s lamplighter -a {} -w"
KEY_IN_SHELL = (
    "ANTHROPIC_API_KEY is set in this shell and is not used. The key is read from"
    " the Keychain. Take it out of .env and of your shell."
)
# The SQLite adapters' tables that the scan reads, by their names in the file.
EVENTS = "events"
INBOX = "inbox"
EFFECTS = "effects"
CHANGES = "changes"
JOBS = "jobs"
DELETED_THINGS = "deleted_things"
DELETED_ROWS = "deleted_rows"
_BLOBS = "blobs"
# The memory store's item files, one per item, named by the item's id.
_MEMORY_ITEMS = Path("memory") / "items"

type HasHit = Callable[[bytes], bool]


def add_key(name: str) -> str:
    """Give what to type to save the key `name` in the Keychain."""
    if name == CHATGPT.name:
        return "To sign in: lamplighter chatgpt sign-in"
    return _ADD_KEY.format(name)


def key_refusal(failure: Failure, name: str) -> str:
    """Give the lines to print when the key `name` cannot be read, with what to type."""
    return f"{failure.message}\n{add_key(name)}"


def hit_line(store: str, name: str) -> str:
    """Give the line the terminal shows when a secret's value reached a store."""
    return (
        f"[A secret's value ({name}) reached the {store} and was replaced."
        " Run lamplighter secrets scan.]"
    )


def check_key(
    secrets: SecretStore, name: str, clock: Clock, out: TextIO, errors: TextIO
) -> int:
    """Read the key `name` and say how long that took. Nothing of the key is shown."""
    start = clock.monotonic()
    found = secrets.get(name)
    took_ms = round((clock.monotonic() - start) * 1000)
    if isinstance(found, Failure):
        print(key_refusal(found, name), file=errors)
        return 1
    print(f"{name}: found, read in {took_ms} ms", file=out)
    return 0


def scan_store(has_hit: HasHit, folder: Path, out: TextIO, errors: TextIO) -> int:
    """Print what `scan_places` found in `folder`, and give 0 only when it found none.

    It prints the count of items with a hit in each store, and their
    places, never a value.
    """
    found = scan_places(has_hit, folder)
    if isinstance(found, str):
        print(found, file=errors)
        return 1
    for store, places in found.items():
        listed = f" ({', '.join(places)})" if places else ""
        print(f"{store}: {len(places)}{listed}", file=out)
    return 1 if any(found.values()) else 0


def scan_places(has_hit: HasHit, folder: Path) -> dict[str, list[str]] | str:
    """Give the places in each store of `folder` holding a secret, or why it cannot.

    Every row of the event log, inbox, ledger, list of changes, jobs and
    deleted things, every blob and every memory item's file is read. A memory is
    listed by its id: the store refuses to save a secret in use, so a hit
    there is a secret added after the fact was saved, and `lamplighter memory
    forget` is the fix. A hit in the changes of a folder is a name it has or
    had, and deleting the folder is the fix. A deleted thing's hits go once
    it is emptied, which the app's Deleted page does. The outbox is not read:
    each of its texts is a copy of one the event log holds. It opens the file
    read only and changes nothing.
    It reads the tables directly because no port lists every inbox row or
    ledger row.
    """
    state = folder / "state.db"
    if not state.is_file():
        return f"There is no store at {state}."
    connection = sqlite3.connect(f"{state.as_uri()}?mode=ro", uri=True)
    try:
        found = {
            "event log": _rows(connection, EVENTS, has_hit, _event_place),
            "inbox": _rows(connection, INBOX, has_hit, _inbox_place),
            "effect ledger": _rows(connection, EFFECTS, has_hit, _effect_place),
            "changes": _rows(connection, CHANGES, has_hit, _change_place),
            "jobs": _rows(connection, JOBS, has_hit, _job_place),
            "deleted things": _deleted(connection, has_hit),
        }
    finally:
        connection.close()
    found["blobs"] = _blobs(folder / _BLOBS, has_hit)
    found["memory"] = _memories(folder / _MEMORY_ITEMS, has_hit)
    return found


def _rows(
    connection: sqlite3.Connection,
    table: str,
    has_hit: HasHit,
    place: Callable[[sqlite3.Row], str],
) -> list[str]:
    connection.row_factory = sqlite3.Row
    places: list[str] = []
    for row in connection.execute(f"SELECT * FROM {table}"):
        texts = (value for value in tuple(row) if isinstance(value, str | bytes))
        if any(has_hit(_bytes(text)) for text in texts):
            places.append(place(row))
    return places


def _deleted(connection: sqlite3.Connection, has_hit: HasHit) -> list[str]:
    # A thing's title is in one table and its rows in the other, and many of
    # them can hold the same secret: the thing is named once.
    places = {
        place
        for table in (DELETED_THINGS, DELETED_ROWS)
        for place in _rows(connection, table, has_hit, _deleted_place)
    }
    return sorted(places)


def _bytes(value: str | bytes) -> bytes:
    return value.encode() if isinstance(value, str) else value


def _event_place(row: sqlite3.Row) -> str:
    # A seq is a place within a session, so the session is named too.
    return f"{row['session_id']} seq {row['seq']}"


def _inbox_place(row: sqlite3.Row) -> str:
    return f"row {row['inbox_id']}"


def _effect_place(row: sqlite3.Row) -> str:
    return f"effect {row['effect_id']}"


def _change_place(row: sqlite3.Row) -> str:
    return f"{row['kind']} {row['thing_id']} change {row['change_id']}"


def _job_place(row: sqlite3.Row) -> str:
    return f"job {row['job_id']}"


def _deleted_place(row: sqlite3.Row) -> str:
    return f"{row['kind']} {row['thing_id']}"


def _blobs(folder: Path, has_hit: HasHit) -> list[str]:
    if not folder.is_dir():
        return []
    return sorted(
        path.name
        for path in folder.iterdir()
        if path.is_file() and not path.is_symlink() and has_hit(path.read_bytes())
    )


def _memories(folder: Path, has_hit: HasHit) -> list[str]:
    if not folder.is_dir():
        return []
    return sorted(
        path.stem
        for path in folder.glob("m-*.md")
        if path.is_file() and not path.is_symlink() and has_hit(path.read_bytes())
    )
