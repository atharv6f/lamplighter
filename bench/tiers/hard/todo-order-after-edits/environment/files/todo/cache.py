"""A SQLite copy of the items, kept so that listing a long list stays fast."""

import sqlite3
from pathlib import Path

from todo.store import Item

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    due TEXT,
    rank INTEGER NOT NULL,
    done INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""
RANKS = {"high": 0, "medium": 1, "low": 2}


class Cache:
    """Holds a copy of the items and the JSON file's stamp when it was made."""

    def __init__(self, folder: Path) -> None:
        self.db = sqlite3.connect(folder / "cache.sqlite3")
        self.db.executescript(SCHEMA)

    def stamp(self) -> str | None:
        row = self.db.execute("SELECT value FROM meta WHERE key = 'stamp'").fetchone()
        return row[0] if row else None

    def fill(self, items: list[Item], stamp: str) -> None:
        with self.db:
            self.db.execute("DELETE FROM items")
            for item in items:
                self._put(item)
            self._set_stamp(stamp)

    def update(self, item: Item, stamp: str) -> None:
        with self.db:
            self._put(item)
            self._set_stamp(stamp)

    def remove(self, item_id: int, stamp: str) -> None:
        with self.db:
            self.db.execute("DELETE FROM items WHERE id = ?", (item_id,))
            self._set_stamp(stamp)

    def ordered_ids(self) -> list[int]:
        rows = self.db.execute(
            "SELECT id FROM items ORDER BY done, due IS NULL, due, rank, id"
        )
        return [row[0] for row in rows]

    def _put(self, item: Item) -> None:
        self.db.execute(
            "INSERT OR IGNORE INTO items (id, title, due, rank, done)"
            " VALUES (?, ?, ?, ?, ?)",
            (item.id, item.title, item.due, RANKS[item.priority], int(item.done)),
        )

    def _set_stamp(self, stamp: str) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES ('stamp', ?)", (stamp,)
        )
