"""Fills a table of a sheet with what a look-up found, the same way each time."""

import json
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import tzinfo
from functools import partial
from itertools import count

from lamplighter.core.artifact_changes import (
    Edited,
    Refused,
    edits_for,
    since,
)
from lamplighter.core.artifact_edits import with_edits
from lamplighter.core.look_up_rows import FoundRows, NotRows, rows_found
from lamplighter.core.row_keys import key_of
from lamplighter.core.sheet import SheetTable, read_sheet
from lamplighter.ports import (
    ROW,
    AddPart,
    ArtifactAt,
    ArtifactForm,
    ArtifactType,
    Failure,
    NewPartId,
    SavedLookUp,
    TakeOutPart,
)

NO_TABLE = "The table the look-up filled is no longer there."
NO_KEY = (
    "Nothing tells two rows of this table apart, so each look-up would add them all"
    " once more. The columns given have to hold every column marked `key`: {keys}."
)
NO_KEY_COLUMN = (
    "This table has no column marked `key`, so nothing tells two rows apart and each"
    " look-up would add them all once more. Mark one with change_artifact first."
)


@dataclass(frozen=True, slots=True)
class Filled:
    """The edits that fill the table, and how many of what was found have no key."""

    edited: Edited
    rows: int
    without_key: int


def table_of(at: ArtifactAt, table: str) -> SheetTable | None:
    """Give a table of a sheet by its id."""
    return next((t for t in read_sheet(at.parts) if t.part_id == table), None)


async def filled(
    forms: Mapping[ArtifactType, ArtifactForm],
    at: ArtifactAt,
    look_up: SavedLookUp,
    answer: str,
    zone: tzinfo,
    new_id: NewPartId,
) -> Filled | Refused | Failure:
    """Give the edits that make the table say what the answer holds.

    A row with the key of one that is there changes that one. The same answer
    again gives no edits.
    """
    table = table_of(at, look_up.table)
    if table is None:
        return Refused(NO_TABLE)
    if problem := _key_problem(table, look_up):
        return Refused(problem)
    columns = {column.part_id: column for column in table.columns}
    found = rows_found(answer, look_up, columns, zone)
    if isinstance(found, NotRows):
        return Refused(found.why)
    edited = await _with_rows(forms, at, table, found, new_id)
    if isinstance(edited, Edited) and look_up.takes_out_rest:
        edited = await _without_rest(forms, edited, table, found)
    if not isinstance(edited, Edited):
        return edited
    return Filled(edited, len(found.rows), found.without_key)


def _key_problem(table: SheetTable, look_up: SavedLookUp) -> str | None:
    keys = {column.part_id: column.name for column in table.columns if column.key}
    if not keys:
        return NO_KEY_COLUMN
    if keys.keys() <= {each.column for each in look_up.columns}:
        return None
    return NO_KEY.format(keys=", ".join(keys.values()))


async def _with_rows(
    forms: Mapping[ArtifactType, ArtifactForm],
    at: ArtifactAt,
    table: SheetTable,
    found: FoundRows,
    new_id: NewPartId,
) -> Edited | Refused | Failure:
    if not found.rows:
        return Edited(at, ())
    text = json.dumps({"rows": found.rows}, ensure_ascii=False)
    change = {"do": "add", "after": table.part_id, "text": text}
    return await edits_for(forms, at, since(at, at), [change], new_id)


async def _without_rest(
    forms: Mapping[ArtifactType, ArtifactForm],
    edited: Edited,
    table: SheetTable,
    found: FoundRows,
) -> Edited | Refused | Failure:
    """Take the rows out that were not found. One with no key was never found."""
    at = edited.at
    # Read into a table with no rows, each row found gives its key just as the
    # sheet keeps it.
    bare = replace(at, parts=tuple(p for p in at.parts if p.kind != ROW))
    read = await _with_rows(forms, bare, table, found, _made_up_ids(at))
    if not isinstance(read, Edited):
        return read
    here = {
        key_of(edit.body, table.columns)
        for edit in read.edits
        if isinstance(edit, AddPart)
    }
    now = table_of(at, table.part_id)
    out = tuple(
        TakeOutPart(row.part_id, at.version)
        for row in (() if now is None else now.rows)
        if (key := key_of(row.cells, table.columns)) and key not in here
    )
    return Edited(with_edits(at, out), (*edited.edits, *out))


def _made_up_ids(at: ArtifactAt) -> NewPartId:
    """Give ids for rows that are read and never saved, none of them in use."""
    taken = {part.part_id for part in at.parts}
    free = (f"p-{number:012x}" for number in count(1))
    return partial(next, (each for each in free if each not in taken))
