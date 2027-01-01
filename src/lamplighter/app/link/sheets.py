"""The reads of a sheet: what it shows, and what is behind a number of it."""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

from lamplighter.app.link.artifacts import MOST_PIECE_CHARS, artifact_at, tab_at
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.owner import told_zone
from lamplighter.core.artifact_tabs import tab_holding, types_in, view_on
from lamplighter.core.sheet import SheetTable
from lamplighter.core.sheet_behind import Behind, behind
from lamplighter.core.sheet_beside import tables_of
from lamplighter.core.sheet_filter import choices_of, only_these, rows_showing, showing
from lamplighter.core.sheet_values import work_out, work_out_or_typed
from lamplighter.core.sheet_view import table_view
from lamplighter.ports import ArtifactAt, Failure, JsonValue, SheetCalculator
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    ColumnChoice,
    PartOfNumber,
    RowBehind,
    RowsCameFrom,
    SheetBehindParams,
    SheetBehindReturns,
    SheetChoicesParams,
    SheetChoicesReturns,
    SheetValuesParams,
    SheetValuesReturns,
)

_NO_SHEET = "That artifact is no sheet."
_NO_NUMBER = "The sheet has no such number."
_NO_COLUMN = "The sheet has no such column."
_OFFSET_OUTSIDE = "offset: must be from 0 to the end of the tables."


# How many sheets are kept worked out: the one in the panel, the one in its
# chat, and an earlier version of either. Each may be a few megabytes.
_MOST_KEPT = 4


@dataclass(frozen=True)
class SheetRead:
    """A sheet as it is read: at one version, and on one day, for `TODAY()`."""

    artifact: str
    version: int
    tab: str | None
    today: date


@dataclass
class WorkedOutSheets:
    """The sheets read last, as the text their pieces are cut from.

    A long sheet comes in several pieces, and working it out may take seconds.
    """

    _texts: dict[SheetRead, str] = field(default_factory=dict[SheetRead, str])

    def find(self, sheet: SheetRead) -> str | None:
        """Give the text of this sheet, if it is one of those kept."""
        return self._texts.get(sheet)

    def keep(self, sheet: SheetRead, text: str) -> None:
        """Keep the text, and let the oldest go when there are too many."""
        self._texts.pop(sheet, None)
        self._texts[sheet] = text
        if len(self._texts) > _MOST_KEPT:
            del self._texts[next(iter(self._texts))]


@dataclass(frozen=True)
class SheetParts:
    """What the reads use: the program that works out a sheet's formulas."""

    calculator: SheetCalculator
    kept: WorkedOutSheets = field(default_factory=WorkedOutSheets)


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
    at = await tab_at(context, params.artifact, params.version, params.tab)
    if isinstance(at, Refusal | Failure):
        return at
    if at.head.type != "sheet":
        return refusal("no_such", _NO_SHEET)
    parts, today = context.own.get(SheetParts), owner_day(context)
    sheet = SheetRead(params.artifact, at.version, params.tab, today)
    offset = params.offset or 0
    # The first piece is worked out anew: a program that failed may run by now.
    text = parts.kept.find(sheet) if offset else None
    if text is None:
        text = await _tables_text(parts.calculator, tables_of(at), today)
        parts.kept.keep(sheet, text)
    if not 0 <= offset <= len(text):
        return refusal("bad_request", _OFFSET_OUTSIDE)
    end = offset + MOST_PIECE_CHARS
    return SheetValuesReturns(
        version=at.version,
        tables=text[offset:end],
        next_offset=end if end < len(text) else None,
        at_pos=at_pos,
    )


async def _tables_text(
    calculator: SheetCalculator, tables: Sequence[SheetTable], today: date
) -> str:
    worked = await work_out_or_typed(calculator, tables, today)
    views: list[JsonValue] = [
        table_view(
            table, values, await showing(calculator, table, values, today), today.year
        )
        for table, values in zip(tables, worked, strict=True)
    ]
    return json.dumps(views, ensure_ascii=False, separators=(",", ":"))


async def sheet_behind(
    context: LinkContext, params: SheetBehindParams
) -> SheetBehindReturns | Refusal | Failure:
    """Give what is behind a number, in the table that has it."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    at = await artifact_at(context, params.artifact, params.version)
    if isinstance(at, Refusal | Failure):
        return at
    found = _tables_with(at, params.part)
    if isinstance(found, Refusal):
        return found
    calculator, today = context.own.get(SheetParts).calculator, owner_day(context)
    for table in found:
        asked = await _as_seen(calculator, table, params.part, today)
        if isinstance(asked, Failure):
            return not_worked_out(asked)
        answer = await behind(calculator, asked, params.part, today)
        if isinstance(answer, Failure):
            return not_worked_out(answer)
        if answer is not None:
            return _record(answer, at, params.part, at_pos)
    return refusal("no_such", _NO_NUMBER)


async def _as_seen(
    calculator: SheetCalculator, table: SheetTable, part: str, today: date
) -> SheetTable | Failure:
    """Give the table that a number is about.

    A column's total stands under the rows that show, so it is about those.
    """
    if not table.filters or part not in table.names():
        return table
    values = await work_out(calculator, table, today)
    if isinstance(values, Failure):
        return values
    return only_these(table, values, rows_showing(table, values, today))


async def sheet_choices(
    context: LinkContext, params: SheetChoicesParams
) -> SheetChoicesReturns | Refusal | Failure:
    """Give what the cells of a column say, to choose from in its filter."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    at = await artifact_at(context, params.artifact, params.version)
    if isinstance(at, Refusal | Failure):
        return at
    found = _tables_with(at, params.column)
    if isinstance(found, Refusal):
        return found
    today = owner_day(context)
    for table in found:
        if params.column not in table.names():
            continue
        calculator = context.own.get(SheetParts).calculator
        values = await work_out(calculator, table, today)
        if isinstance(values, Failure):
            return not_worked_out(values)
        choices, more = choices_of(table, values, params.column, today)
        return SheetChoicesReturns(
            choices=tuple(
                ColumnChoice(words=each.words, count=each.count, on=each.on)
                for each in choices
            ),
            more=more,
            at_pos=at_pos,
        )
    return refusal("no_such", _NO_COLUMN)


def _tables_with(at: ArtifactAt, part: str) -> tuple[SheetTable, ...] | Refusal:
    # A number and a column have ids of their own, so no tab need be named.
    if "sheet" not in types_in(at, None):
        return refusal("no_such", _NO_SHEET)
    return tables_of(view_on(at, part)[0])


def _record(
    found: Behind, at: ArtifactAt, part: str, at_pos: int
) -> SheetBehindReturns:
    tab = tab_holding(at, part)
    others = [tab_holding(at, table) for table in found.other_tables]
    return SheetBehindReturns(
        tab=None if tab is None else tab.part_id,
        other_tabs=tuple(
            dict.fromkeys(each.part_id for each in others if each and each != tab)
        ),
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
                columns=part.columns,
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
    "sheet.choices": sheet_choices,
}
