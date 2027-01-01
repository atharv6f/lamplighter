"""The tool that fills a sheet with a look-up its run made: its words and its reading.

A run that writes rows itself writes them a little otherwise each morning, and only
a run can do it again. With this tool the run says once where each column's cell
is in what a read tool gave. Code makes the rows, and the app can look the same up
again when you press the round arrow, with no model.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import tzinfo

from lamplighter.core.accounts import is_connector_name
from lamplighter.core.artifact_changes import Refused
from lamplighter.core.artifact_tabs import types_in
from lamplighter.core.last_answer import LastAnswer, last_answer
from lamplighter.core.look_up_rows import names_not_there
from lamplighter.core.page_rows import sheet_named
from lamplighter.core.sheet import SheetTable, read_sheet
from lamplighter.core.sheet_filling import Filled, filled
from lamplighter.core.sheet_formula import plain_name
from lamplighter.ports import (
    MOST_LOOK_UPS,
    ArtifactAt,
    ArtifactForm,
    ArtifactType,
    BlobStore,
    EventLog,
    Failure,
    FilledColumn,
    JsonObject,
    NewPartId,
    SavedLookUp,
    ToolSpec,
)

FILL_SHEET = "fill_sheet"
_MOST_COLUMNS = 40
_MOST_PLACE_CHARS = 200

NOT_A_SHEET = "Only a sheet has rows to fill, and {id} is a {type}.{rows_in}"
_ROWS_IN = " Its rows are in the sheet {sheet}: give that id."
WHICH_TABLE = "Give table, the id of one of its tables: {tables}."
NOT_CALLED = (
    "{tool} gave nothing in this run yet. Call it first, and call fill_sheet when you"
    " have its answer."
)
NOT_A_READ = (
    "{tool} can't be used here. Only a tool that reads from one of the user's accounts"
    " can. Write the rows with change_artifact instead."
)
NO_COLUMN = "The table has no column {column}. It has: {columns}."
WORKED_OUT = "{column} is worked out by its formula, so leave it out."
TWICE = "Give each column once: {column} is there twice."
TAKES_EACH_OTHERS = (
    "Another look-up of this run fills the same table, so taking the rest out would"
    " take its rows out. Leave out take_out_rest in both."
)
TOO_MANY = (
    "This run has filled the sheet with {most} look-ups, and more are not kept. Write"
    " the rows of this one with change_artifact."
)

SPEC = ToolSpec(
    name=FILL_SHEET,
    description=(
        "Put what a tool of the user's accounts just found into a table of a sheet:"
        " add one new row to a list that grows, or bring all of them up to date. Call"
        " that tool first. Then say here where each column's cell is in its answer,"
        " and code writes the rows. Always use it, and not change_artifact, when the"
        " rows stand in the answer as they are, even for one or two: it is exact, and"
        " only then can the user bring the sheet up to date between two runs with one"
        " press. Every other row stays as it is. A row with the same key as one that"
        " is there changes that row and is never added twice, and what the user typed"
        " stays. Leave out a column that the answer says nothing of. For rows you have"
        " to think about, such as a summary, use change_artifact."
    ),
    arguments_schema={
        "type": "object",
        "properties": {
            "id": {
                "type": "string",
                "minLength": 1,
                "maxLength": 20,
                "description": "The sheet's id, a- and 12 letters or digits.",
            },
            "table": {
                "type": "string",
                "minLength": 1,
                "maxLength": 20,
                "description": "The table's id, for a sheet with more than one.",
            },
            "tool": {
                "type": "string",
                "minLength": 1,
                "maxLength": 200,
                "description": (
                    "The tool whose answer has the rows. Its newest answer is used."
                ),
            },
            "rows_at": {
                "type": "string",
                "maxLength": _MOST_PLACE_CHARS,
                "description": (
                    "The name of the list in the answer, such as events, with a dot"
                    " between names. Empty when the answer is the list itself."
                ),
            },
            "columns": {
                "type": "array",
                "minItems": 1,
                "maxItems": _MOST_COLUMNS,
                "items": {
                    "type": "object",
                    "properties": {
                        "column": {
                            "type": "string",
                            "minLength": 1,
                            "maxLength": 256,
                            "description": "The column's name in the sheet.",
                        },
                        "found_at": {
                            "type": "string",
                            "minLength": 1,
                            "maxLength": _MOST_PLACE_CHARS,
                            "description": (
                                "The name of its value in each thing of the list,"
                                " such as summary or start.dateTime."
                            ),
                        },
                    },
                    "required": ["column", "found_at"],
                    "additionalProperties": False,
                },
            },
            "take_out_rest": {
                "type": "boolean",
                "description": (
                    "True takes out the rows that the answer no longer has. Only when"
                    " the table is to hold just what is there now, such as today's"
                    " meetings, and never for a list that grows."
                ),
            },
        },
        "required": ["id", "tool", "rows_at", "columns"],
        "additionalProperties": False,
    },
)


@dataclass(frozen=True, slots=True)
class SheetFill:
    """What a call does to the sheet, and the look-up to keep with it."""

    filled: Filled
    look_up: SavedLookUp


@dataclass(frozen=True, slots=True)
class FillCall:
    """What the work of one call reads. `kept` are the look-ups the sheet has."""

    session_id: str
    arguments: JsonObject
    log: EventLog
    blobs: BlobStore
    kept: tuple[SavedLookUp, ...]


async def sheet_fill(
    call: FillCall,
    forms: Mapping[ArtifactType, ArtifactForm],
    at: ArtifactAt,
    zone: tzinfo,
    new_id: NewPartId,
) -> SheetFill | Refused | Failure:
    """Give the edits that write what the named tool found, or why there are none."""
    tool = str(call.arguments["tool"])
    table = _table(call.arguments, at)
    if isinstance(table, Refused):
        return table
    columns = _columns(call.arguments, table)
    if isinstance(columns, Refused):
        return columns
    if not is_connector_name(tool):
        return Refused(NOT_A_READ.format(tool=tool))
    answer = await last_answer(call.log, call.blobs, call.session_id, tool)
    if isinstance(answer, Failure):
        return answer
    if answer is None:
        return Refused(NOT_CALLED.format(tool=tool))
    if not answer.reads:
        return Refused(NOT_A_READ.format(tool=tool))
    look_up = _look_up(call, table, columns, answer)
    beside = _beside(look_up, call.kept)
    if len(beside) >= MOST_LOOK_UPS:
        return Refused(TOO_MANY.format(most=MOST_LOOK_UPS))
    if _take_each_others(look_up, beside):
        return Refused(TAKES_EACH_OTHERS)
    if wrong := names_not_there(answer.text, look_up):
        return Refused(wrong)
    done = await filled(forms, at, look_up, answer.text, zone, new_id)
    return SheetFill(done, look_up) if isinstance(done, Filled) else done


def _table(arguments: JsonObject, at: ArtifactAt) -> SheetTable | Refused:
    if "sheet" not in types_in(at, None):
        named = sheet_named(at.parts)
        return Refused(
            NOT_A_SHEET.format(
                id=at.head.artifact_id,
                type=at.head.type,
                rows_in="" if named is None else _ROWS_IN.format(sheet=named),
            )
        )
    tables, asked = read_sheet(at.parts), arguments.get("table")
    if asked is None and len(tables) == 1:
        return tables[0]
    for table in tables:
        if table.part_id == asked:
            return table
    named = ", ".join(f"{table.part_id} ({table.name})" for table in tables)
    return Refused(WHICH_TABLE.format(tables=named))


def _columns(
    arguments: JsonObject, table: SheetTable
) -> tuple[FilledColumn, ...] | Refused:
    there = {plain_name(column.name): column for column in table.columns}
    given: dict[str, FilledColumn] = {}
    asked = arguments["columns"]
    for each in asked if isinstance(asked, list) else ():
        if not isinstance(each, dict):
            raise ValueError("the schema lets only objects through")
        name = str(each["column"])
        column = there.get(plain_name(name))
        if column is None:
            names = ", ".join(column.name for column in table.columns)
            return Refused(NO_COLUMN.format(column=name, columns=names))
        if column.formula is not None:
            return Refused(WORKED_OUT.format(column=column.name))
        if column.part_id in given:
            return Refused(TWICE.format(column=column.name))
        found_at = str(each["found_at"])
        given[column.part_id] = FilledColumn(column.part_id, found_at)
    return tuple(given.values())


def _look_up(
    call: FillCall,
    table: SheetTable,
    columns: tuple[FilledColumn, ...],
    answer: LastAnswer,
) -> SavedLookUp:
    return SavedLookUp(
        table=table.part_id,
        tool=str(call.arguments["tool"]),
        arguments=answer.arguments,
        rows_at=str(call.arguments["rows_at"]).strip(),
        columns=columns,
        takes_out_rest=call.arguments.get("take_out_rest") is True,
        session_id=call.session_id,
        looked_at=answer.at,
    )


def _beside(
    look_up: SavedLookUp, kept: tuple[SavedLookUp, ...]
) -> tuple[SavedLookUp, ...]:
    """Give the other look-ups of the same run that the sheet keeps."""
    return tuple(
        each
        for each in kept
        if each.session_id == look_up.session_id and not each.same_call(look_up)
    )


def _take_each_others(look_up: SavedLookUp, beside: tuple[SavedLookUp, ...]) -> bool:
    """Say whether this look-up or another would take the other's rows out."""
    return any(
        look_up.takes_out_rest or each.takes_out_rest
        for each in beside
        if each.table == look_up.table
    )
