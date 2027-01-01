"""Finds what you wrote and took out of a sheet's rows yourself, from its versions."""

import json
import sqlite3
from collections.abc import Iterable, Sequence
from itertools import groupby

from lamplighter.adapters.sqlite.artifact_cells import cells_in, same_cell
from lamplighter.ports import (
    ROW,
    ByYou,
    JsonObject,
    JsonValue,
    TakenOutRow,
    YourHand,
    by_from_json,
    read_saved_json,
)

# Each version's first change says who made it, as the list of versions has it.
_MADE_BY = """
SELECT at_version, made_by, became FROM changes AS h
WHERE kind = 'artifact' AND thing_id = ? AND at_version <= ?
  AND change_id = (SELECT min(change_id) FROM changes AS e
    WHERE e.kind = 'artifact' AND e.thing_id = h.thing_id
      AND e.at_version = h.at_version)
"""
# All that the rows you ever wrote in have held. `versions` is a JSON list.
_HELD = """
SELECT c.part_id, c.since, c.body FROM artifact_contents AS c
WHERE c.artifact_id = ?1 AND c.since <= ?2 AND c.part_id IN (
    SELECT w.part_id FROM artifact_contents AS w
    WHERE w.artifact_id = ?1 AND w.since IN (SELECT value FROM json_each(?3)))
  AND EXISTS (SELECT 1 FROM artifact_layouts AS l
    WHERE l.artifact_id = ?1 AND l.part_id = c.part_id AND l.kind = ?4)
ORDER BY c.part_id, c.since
"""
# A row that was moved has another layout from that version on.
_TAKEN_OUT = """
SELECT l.parent, (SELECT c.body FROM artifact_contents AS c
    WHERE c.artifact_id = l.artifact_id AND c.part_id = l.part_id
      AND c.since < l.until ORDER BY c.since DESC LIMIT 1)
FROM artifact_layouts AS l
WHERE l.artifact_id = ?1 AND l.kind = ?4 AND l.until <= ?2
  AND l.until IN (SELECT value FROM json_each(?3))
  AND NOT EXISTS (SELECT 1 FROM artifact_layouts AS n
    WHERE n.artifact_id = l.artifact_id AND n.part_id = l.part_id
      AND n.since >= l.until AND n.since <= ?2)
ORDER BY l.until, l.place
"""


def your_hand(c: sqlite3.Connection, artifact_id: str, version: int) -> YourHand:
    """Give what you wrote and took out yourself, as it was at a version."""
    yours = _yours(c.execute(_MADE_BY, (artifact_id, version)))
    if not yours:
        return YourHand()
    asked = (artifact_id, version, json.dumps(sorted(yours)), ROW)
    cells = {
        part_id: columns
        for part_id, held in groupby(c.execute(_HELD, asked), key=lambda row: row[0])
        if (columns := _columns_of(tuple(held), yours))
    }
    out = tuple(
        TakenOutRow(parent, cells_in(body))
        for parent, body in c.execute(_TAKEN_OUT, asked)
    )
    return YourHand(cells, out)


def _yours(rows: Iterable[tuple[int, str, str | None]]) -> frozenset[int]:
    # Putting an earlier version back wrote nothing: it says again what was
    # there, which a run may have written.
    return frozenset(
        version
        for version, by, became in rows
        if isinstance(by_from_json(read_saved_json(by)), ByYou)
        and "back_to" not in json.loads(became or "{}")
    )


def _columns_of(
    held: Sequence[tuple[str, int, str]], yours: frozenset[int]
) -> JsonObject:
    """Give the columns of one row whose cell you wrote last, and what stood there."""
    before, columns = cells_in(None), dict[str, JsonValue]()
    for _, version, body in held:
        now = cells_in(body)
        wrote = {
            column
            for column in before.keys() | now.keys()
            if not same_cell(before.get(column), now.get(column))
        }
        for column in wrote:
            if version in yours:
                # Of several corrections in a row, the first says what a run wrote.
                columns.setdefault(column, before.get(column))
            else:
                columns.pop(column, None)
        before = now
    return columns
