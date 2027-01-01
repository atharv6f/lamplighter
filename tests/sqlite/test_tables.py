"""Tests that the one list of tables names all the store's layout holds."""

import sqlite3
from pathlib import Path

from lamplighter.adapters.sqlite.retention import hashes_in_use
from lamplighter.adapters.sqlite.tables import TABLES
from tests.sqlite.helpers import opened

# A delete leaves the run ledger's row of a job, or the job would run again.
# A comment on an artifact outlives the chat it was written in. A send of one names
# a session that is no chat, and goes with its artifact.
_KEEPS_A_CHAT = {"occurrences", "artifact_comments", "artifact_sends"}


# The tables with JSON whose key is a text, which SQLite makes no value for.
_TEXT_KEYS = {
    "act_requests": ("request_id",),
    "operations": ("operation_id",),
    "occurrences": ("key",),
    "deleted_things": ("kind", "thing_id"),
    "findings": ("finding_id",),
    "jobs": ("job_id",),
    "artifact_comments": ("comment_id",),
}


def test_every_table_and_text_column_of_the_layout_is_listed(tmp_path: Path) -> None:
    connection = opened(tmp_path / "state.db")
    layout = {
        table: {
            column
            for (column,) in connection.execute(
                "SELECT name FROM pragma_table_info(?) WHERE type = 'TEXT'", (table,)
            )
        }
        for (table,) in connection.execute(
            # A word index and the tables it keeps for itself hold no text
            # but that of a table which is listed.
            "SELECT name FROM pragma_table_list WHERE type = 'table'"
            " AND schema = 'main' AND name NOT LIKE 'sqlite_%'"
        )
    }
    listed = {table.name: {*table.json, *table.plain} for table in TABLES}
    assert listed == layout
    assert len(TABLES) == len(listed)


def test_no_column_is_listed_both_as_json_and_as_plain() -> None:
    json = {column for table in TABLES for column in table.json}
    plain = {column for table in TABLES for column in table.plain}
    # An export reads a column as JSON by its name alone, whatever its table.
    assert json & plain == set()


def test_every_table_that_names_a_chat_says_which_rows_its_delete_takes() -> None:
    left = {
        table.name
        for table in TABLES
        if "chat" not in table.rows_of
        and any(column.endswith("session_id") for column in table.plain)
    }
    assert left == _KEEPS_A_CHAT


def test_a_blob_named_in_any_json_column_is_in_use(tmp_path: Path) -> None:
    connection = opened(tmp_path / "state.db")
    named: set[str] = set()
    for table in TABLES:
        for column in table.json:
            sha256 = f"{len(named) + 1:064x}"
            named.add(sha256)
            _save_only(connection, table.name, column, f'{{"sha256":"{sha256}"}}')
    assert hashes_in_use(connection) == named


def _save_only(
    connection: sqlite3.Connection, table: str, column: str, text: str
) -> None:
    """Save one row whose other columns hold as little as the layout lets them."""
    row: dict[str, object] = {column: text}
    for name, kind in connection.execute(
        'SELECT name, type FROM pragma_table_info(?) WHERE "notnull"',
        (table,),
    ):
        # The text is one no other row has, for the columns that must differ.
        row.setdefault(name, 1 if kind == "INTEGER" else f"{table}.{column}")
    for key in _TEXT_KEYS.get(table, ()):
        row[key] = f"{table}.{column}"
    names = ", ".join(f'"{name}"' for name in row)
    marks = ", ".join("?" * len(row))
    connection.execute(
        f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(row.values())
    )
