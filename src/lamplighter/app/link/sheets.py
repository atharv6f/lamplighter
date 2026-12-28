"""The reads of a sheet: what it shows, and what is behind a number of it."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from lamplighter.app.link.artifacts import MOST_PIECE_CHARS, artifact_at
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.owner import told_zone
from lamplighter.core.sheet import SheetTable, read_sheet
from lamplighter.core.sheet_behind import Behind, behind
from lamplighter.core.sheet_values import work_out
from lamplighter.core.sheet_view import table_view
from lamplighter.ports import ArtifactAt, Failure, JsonValue, SheetCalculator
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    PartOfNumber,
    RowBehind,
    RowsCameFrom,
    SheetBehindParams,
    SheetBehindReturns,
    SheetValuesParams,
    SheetValuesReturns,
)

_NO_SHEET = "That artifact is no sheet."
_NO_NUMBER = "The sheet has no such number."
_OFFSET_OUTSIDE = "offset: must be from 0 to the end of the tables."


@dataclass(frozen=True)
class SheetParts:
    """What the reads use: the program that works out a sheet's formulas."""

    calculator: SheetCalculator


def not_worked_out(failure: Failure) -> Refusal:
    """Give the answer for what couldn't be worked out or made into a file.

    A failed store is a Failure, which ends the service so that it starts anew. A
    sheet that is too heavy, or a program beside the service that failed, is no
    reason for that: it would end again each time you look at the sheet.
    """
    return refusal("not_worked_out", failure.message)


def owner_day(context: LinkContext) -> date:
    """Give the day it is for you, which `TODAY()` in a sheet is."""
    zone = told_zone(context.settings.held.get())
    return context.clock.now().astimezone(zone).date()


async def sheet_values(
    context: LinkContext, params: SheetValuesParams
) -> SheetValuesReturns | Refusal | Failure:
    """Give what every cell, total and number shows, with the piece at `offset`."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    found = await _sheet_at(context, params.artifact, params.version)
    if isinstance(found, Refusal | Failure):
        return found
    at, tables = found
    calculator = context.own.get(SheetParts).calculator
    today = owner_day(context)
    views: list[JsonValue] = []
    for table in tables:
        values = await work_out(calculator, table, today)
        if isinstance(values, Failure):
            return not_worked_out(values)
        views.append(table_view(table, values, today.year))
    text = json.dumps(views, ensure_ascii=False, separators=(",", ":"))
    offset = params.offset or 0
    if not 0 <= offset <= len(text):
        return refusal("bad_request", _OFFSET_OUTSIDE)
    end = offset + MOST_PIECE_CHARS
    return SheetValuesReturns(
        version=at.version,
        tables=text[offset:end],
        next_offset=end if end < len(text) else None,
        at_pos=at_pos,
    )


async def sheet_behind(
    context: LinkContext, params: SheetBehindParams
) -> SheetBehindReturns | Refusal | Failure:
    """Give what is behind a number, in the table that has it."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    found = await _sheet_at(context, params.artifact, params.version)
    if isinstance(found, Refusal | Failure):
        return found
    calculator = context.own.get(SheetParts).calculator
    for table in found[1]:
        answer = await behind(calculator, table, params.part, owner_day(context))
        if isinstance(answer, Failure):
            return not_worked_out(answer)
        if answer is not None:
            return _record(answer, at_pos)
    return refusal("no_such", _NO_NUMBER)


async def _sheet_at(
    context: LinkContext, artifact: str, version: int | None
) -> tuple[ArtifactAt, tuple[SheetTable, ...]] | Refusal | Failure:
    at = await artifact_at(context, artifact, version)
    if isinstance(at, Refusal | Failure):
        return at
    if at.head.type != "sheet":
        return refusal("no_such", _NO_SHEET)
    return at, read_sheet(at.parts)


def _record(found: Behind, at_pos: int) -> SheetBehindReturns:
    return SheetBehindReturns(
        name=found.name,
        shown=found.value,
        parts=tuple(
            PartOfNumber(
                words=part.words,
                shown=part.value,
                rows=tuple(
                    RowBehind(part=row.part_id, cells=row.cells) for row in part.rows
                ),
                count=part.count,
            )
            for part in found.parts
        ),
        came_from=tuple(
            RowsCameFrom(kind=each.kind, count=each.count, titles=each.titles)
            for each in found.came_from
        ),
        at_pos=at_pos,
    )


READS: Mapping[str, ReadHandler] = {
    "sheet.values": sheet_values,
    "sheet.behind": sheet_behind,
}
