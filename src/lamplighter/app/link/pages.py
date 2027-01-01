"""What an open page asks of the service: its rows, a save, and that it broke."""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import cast

from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.artifact_change import ChangeParts, not_saved
from lamplighter.app.link.artifacts import MOST_PIECE_CHARS, artifact_at, tab_at
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.sheets import SheetParts, not_worked_out, owner_day
from lamplighter.core import artifact_replies as replies
from lamplighter.core.artifact_changes import Refused, edits_for, part_ids, since
from lamplighter.core.page_rows import (
    RowRefused,
    cells_refused,
    may_hold_rows,
    row_refused,
    rows_behind,
    rows_told,
    sheet_named,
    table_named,
)
from lamplighter.core.sheet import SheetTable
from lamplighter.core.sheet_beside import tables_of
from lamplighter.core.tabbed_form import TabbedForm
from lamplighter.ports import (
    AddPart,
    ArtifactAt,
    ArtifactChange,
    ArtifactEdit,
    ArtifactHead,
    ByYou,
    Failure,
    JsonObject,
    PageFault,
    artifact_part_id_for,
    page_error_name,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    PageBehindParams,
    PageBehindReturns,
    PageBrokeParams,
    PageBrokeReturns,
    PageRowsParams,
    PageRowsReturns,
    PageSaveParams,
    PageSaveReturns,
    RowBehind,
)

_NO_SHEET = "The sheet with this page's rows isn't there."
_OFFSET_OUTSIDE = "offset: must be from 0 to the end of the tables."
_NO_CELLS = "cells: must be a JSON object."
_NO_ROW = "row: must be a row's id."
_THERE_ALREADY = "There is such a row already. Save it instead."


@dataclass(frozen=True, slots=True)
class _Rows:
    """A page, and the sheet its rows are in at a version."""

    page: ArtifactHead
    sheet: ArtifactAt
    tables: tuple[SheetTable, ...]


async def page_rows(
    context: LinkContext, params: PageRowsParams
) -> PageRowsReturns | Refusal | Failure:
    """Give the rows of every table of the page's sheet, from `offset` on."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    rows = await _rows_of(
        context, params.page, params.tab, params.version, params.page_version
    )
    if isinstance(rows, Refusal | Failure):
        return rows
    calculator = context.own.get(SheetParts).calculator
    told = await rows_told(calculator, rows.tables, owner_day(context))
    if isinstance(told, Failure):
        return not_worked_out(told)
    text = json.dumps(told, ensure_ascii=False, separators=(",", ":"))
    offset = params.offset or 0
    if not 0 <= offset <= len(text):
        return refusal("bad_request", _OFFSET_OUTSIDE)
    end = offset + MOST_PIECE_CHARS
    return PageRowsReturns(
        sheet=rows.sheet.head.artifact_id,
        version=rows.sheet.version,
        tables=text[offset:end],
        next_offset=end if end < len(text) else None,
        at_pos=at_pos,
    )


async def page_behind(
    context: LinkContext, params: PageBehindParams
) -> PageBehindReturns | Refusal | Failure:
    """Give the rows that a number on the page is made from."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    rows = await _rows_of(context, params.page, params.tab, None)
    if isinstance(rows, Refusal | Failure):
        return rows
    table = table_named(rows.tables, params.table)
    if isinstance(table, RowRefused):
        return refusal("no_such", table.why)
    calculator = context.own.get(SheetParts).calculator
    found = await rows_behind(calculator, table, params.rows, owner_day(context))
    if isinstance(found, Failure):
        return not_worked_out(found)
    return PageBehindReturns(
        sheet=rows.sheet.head.artifact_id,
        title=rows.sheet.head.title,
        columns=tuple(column.name for column in table.columns),
        rows=tuple(RowBehind(part=row.part_id, cells=row.cells) for row in found.rows),
        count=found.count,
        at_pos=at_pos,
    )


async def _rows_of(
    context: LinkContext,
    page_id: str,
    tab: str | None,
    version: int | None,
    page_version: int | None = None,
) -> _Rows | Refusal | Failure:
    page = await tab_at(context, page_id, page_version, tab)
    if isinstance(page, Refusal | Failure):
        return page
    # The page's text names the sheet, and never the caller: a script that
    # could name one could read every sheet you have.
    named = sheet_named(page.parts)
    if named is None:
        return refusal("no_such", _NO_SHEET)
    sheet = await artifact_at(context, named, version)
    if isinstance(sheet, Failure):
        return sheet
    if isinstance(sheet, Refusal) or not may_hold_rows(page.head, sheet):
        return refusal("no_such", _NO_SHEET)
    return _Rows(page.head, sheet, tables_of(sheet))


async def page_save(context: LinkContext, params: PageSaveParams, client: str) -> Plan:
    """Plan to save one row.

    It is worked out on the version of the sheet the page has, as a change in
    the sheet itself is, so the same request after a kill saves the same.
    """

    async def write() -> PageSaveReturns | Refusal | Failure:
        rows = await _rows_of(context, params.page, params.tab, params.version)
        if isinstance(rows, Refusal | Failure):
            return rows
        change = _change(rows.tables, params)
        if isinstance(change, Refusal):
            return change
        return await _saved(context, rows, change, params, client)

    return Plan(way=Written(write), state="")


def _change(
    tables: Sequence[SheetTable], params: PageSaveParams
) -> JsonObject | Refusal:
    """Give the save as a change of the sheet, once it is about one row alone."""
    table = table_named(tables, params.table)
    if isinstance(table, RowRefused):
        return refusal("bad_change", table.why)
    if params.kind != "add":
        if params.row is None:
            return refusal("bad_request", _NO_ROW)
        if wrong := row_refused(table, params.row):
            return refusal("bad_change", wrong.why)
        if params.kind == "remove":
            return {"do": "remove", "part": params.row}
    cells = _cells(params.cells)
    if cells is None:
        return refusal("bad_request", _NO_CELLS)
    if wrong := cells_refused(table, cells):
        return refusal("bad_change", wrong.why)
    if params.kind == "write":
        return {"do": "write", "part": params.row, "text": json.dumps(cells)}
    return {"do": "add", "after": table.part_id, "text": json.dumps({"rows": [cells]})}


def _cells(text: str | None) -> JsonObject | None:
    try:
        value: object = json.loads(text or "")
    except (ValueError, RecursionError):
        return None
    return cast(JsonObject, value) if isinstance(value, dict) else None


async def _saved(
    context: LinkContext,
    rows: _Rows,
    change: JsonObject,
    params: PageSaveParams,
    client: str,
) -> PageSaveReturns | Refusal | Failure:
    artifacts, at = context.own.get(ChangeParts).artifacts, rows.sheet
    form = TabbedForm(artifacts.forms, "sheet")
    new_id = part_ids(lambda count: artifact_part_id_for(params.request_id, count))
    edited = await edits_for(artifacts.forms, at, since(at, at), [change], new_id)
    if isinstance(edited, Refused):
        return refusal("bad_change", edited.why)
    if isinstance(edited, Failure):
        # No store is asked to work a change out, so none has failed.
        return refusal("bad_change", edited.message)
    if params.kind == "add" and not _only_adds(edited.edits):
        # A sheet finds a row by its key, and a chat that adds one with a key
        # that is there means that row. A page's add would then overwrite what
        # you typed another day.
        return refusal("bad_change", _THERE_ALREADY)
    changed = tuple(getattr(edit, "part_id", "") for edit in edited.edits)
    row = params.row or changed[0]
    saved = await artifacts.store.save(
        ArtifactChange(
            artifact_id=at.head.artifact_id,
            change_id=params.request_id,
            edits=edited.edits,
            by=ByYou(client),
            # What is typed beside a private page may say something private,
            # and what a page with words from outside saves may hold some.
            asker="private_run" if rows.page.private else "you",
            outside=rows.page.outside,
            line=replies.version_line(edited.at, form, changed),
        )
    )
    if isinstance(saved, Failure):
        return not_saved(saved)
    return PageSaveReturns(version=saved.version, row=row, at_pos=0)


def _only_adds(edits: Sequence[ArtifactEdit]) -> bool:
    return len(edits) == 1 and isinstance(edits[0], AddPart)


async def page_broke(
    context: LinkContext, params: PageBrokeParams, client: str
) -> Plan:
    """Plan to keep how a page broke, for the next time a chat reads the page."""
    del client

    async def keep() -> PageBrokeReturns | Refusal | Failure:
        page = await tab_at(context, params.page, params.version, params.tab)
        if isinstance(page, Refusal | Failure):
            return page
        line = params.line if params.line and params.line > 0 else None
        fault = PageFault(params.kind, line, page_error_name(params.error))
        context.own.get(ChangeParts).artifacts.page_breaks.add(
            params.page, params.version, params.tab, fault
        )
        return PageBrokeReturns(at_pos=0)

    return Plan(way=Written(keep), state="")


READS: Mapping[str, ReadHandler] = {
    "page.rows": page_rows,
    "page.behind": page_behind,
}

ACTS: Mapping[str, ActRow] = {
    "page.save": ActRow(handler=page_save),
    "page.broke": ActRow(handler=page_broke),
}
