"""Keeps the look-ups that filled a sheet, beside it."""

import json
import sqlite3
from collections.abc import Sequence

from lamplighter.ports import SavedLookUp, from_stored, saved_json


def look_ups_of(c: sqlite3.Connection, artifact_id: str) -> tuple[SavedLookUp, ...]:
    """Give the look-ups of a sheet, in the order they are to be run again."""
    rows = c.execute(
        "SELECT look_up FROM artifact_look_ups WHERE artifact_id = ? ORDER BY number",
        (artifact_id,),
    )
    return tuple(from_stored(SavedLookUp, json.loads(row[0])) for row in rows)


def keep_look_ups(
    c: sqlite3.Connection, artifact_id: str, given: Sequence[SavedLookUp]
) -> None:
    """Keep the look-ups given, in place of the same ones and of an older run's.

    A run looks everything up anew, so what a run before it asked for would
    only bring yesterday's rows back.
    """
    if not given:
        return
    runs = {each.session_id for each in given}
    kept = [
        each
        for each in look_ups_of(c, artifact_id)
        if each.session_id in runs and not any(map(each.same_call, given))
    ]
    c.execute("DELETE FROM artifact_look_ups WHERE artifact_id = ?", (artifact_id,))
    c.executemany(
        "INSERT INTO artifact_look_ups (artifact_id, number, look_up) VALUES (?, ?, ?)",
        [
            (artifact_id, number, saved_json(each))
            for number, each in enumerate((*kept, *given), start=1)
        ],
    )
