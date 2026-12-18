"""The fold a search compares in, added to a connection as an SQL function.

SQLite's own lower() folds only ASCII, so a search folds the stored text
with Python's casefold, which folds every script the way the words were.
"""

import sqlite3

# The function's name in SQL.
FOLDED = "lamplighter_casefold"


def add_casefold(connection: sqlite3.Connection) -> None:
    """Make `FOLDED` callable in SQL on `connection`. Adding it twice is harmless."""
    connection.create_function(FOLDED, 1, _casefold, deterministic=True)


def holds_every(column: str, words: int) -> str:
    """Give the SQL that `column`, folded, holds each of `words` parameters."""
    return "".join(f" AND instr({FOLDED}({column}), ?) > 0" for _ in range(words))


def _casefold(text: object) -> str | None:
    return text.casefold() if isinstance(text, str) else None
