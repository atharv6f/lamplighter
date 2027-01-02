"""The sheet that a call attaches, made into an Excel file by code.

A tool that takes one asks its model for the sheet's id. Before the call is
decided, the file is made and its bytes are kept, and the call goes on with that
file in place of the id. So no model writes a file, the rules read what is in it,
and your yes is to these very bytes, whatever is changed in the sheet meanwhile.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC

from lamplighter.core.artifact_known import ArtifactReader
from lamplighter.core.artifact_opening import head_for, refusal_of
from lamplighter.core.artifact_replies import NO_SUCH
from lamplighter.core.artifact_tabs import held_as
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import OpenCall, RunView
from lamplighter.core.sheet_excel import EXCEL_MEDIA_TYPE
from lamplighter.ports import (
    HANDED_FILE_SCHEMA,
    ArtifactAt,
    ByRun,
    Event,
    EventLog,
    Failure,
    HandedFile,
    JsonObject,
    JsonValue,
    ToolCallPart,
    ToolEntry,
    ToolResult,
    effect_key,
)

# The argument that names the sheet, as a model gives it.
SHEET = "sheet"
# The field of a question that keeps the file, by the argument that holds it.
ATTACHED = "attached"
_SHEET_SCHEMA: JsonObject = {
    "type": "string",
    "minLength": 1,
    "description": (
        "The id of the sheet, as make_artifact or find_artifacts gave it. The app"
        " makes the Excel file from it."
    ),
}
_NOT_A_SHEET = "{id} is no sheet. Only a sheet can be attached. Nothing was saved."
_NO_SHEETS_HERE = "This session has no sheets, so none can be attached."


@dataclass(frozen=True, slots=True)
class AttachedSheet:
    """The file that a call attaches, what it says, and what its writers had read.

    `words` is all that is in the file. `written_after` are the events of the other
    sessions that wrote in the sheet, and `writer_deleted` says that one of them has
    none any more. All three are empty for a file that was decided about before.
    """

    into: str
    file: JsonObject
    words: str = ""
    written_after: tuple[Event, ...] = ()
    writer_deleted: bool = False

    def put_in(self, call: OpenCall) -> OpenCall:
        """Give the call with the file in place of the sheet's id."""
        return replace(call, call=_with_file(call.call, {self.into: self.file}))


def asks_for_a_sheet(schema: JsonObject, into: str) -> JsonObject:
    """Give a tool's schema as its model sees it: with the sheet's id for the file."""
    return _renamed(schema, into, SHEET, _SHEET_SCHEMA)


def takes_the_file(entry: ToolEntry) -> JsonObject:
    """Give the schema that a call fits once its file is made."""
    schema = entry.spec.arguments_schema
    if entry.sheet_into is None:
        return schema
    return _renamed(schema, SHEET, entry.sheet_into, HANDED_FILE_SCHEMA)


def attached_of(call: OpenCall, entry: ToolEntry) -> JsonObject:
    """Give what a question keeps of the file its call attaches, or nothing."""
    if entry.sheet_into is None:
        return {}
    return {ATTACHED: {entry.sheet_into: (call.call.arguments or {})[entry.sheet_into]}}


def as_asked(call: ToolCallPart, question: JsonObject) -> ToolCallPart:
    """Give a call as its question showed it: with the file, if it attaches one."""
    attached = question.get(ATTACHED)
    return _with_file(call, attached) if isinstance(attached, dict) else call


async def attached_sheet(
    session_id: str, view: RunView, call: OpenCall, into: str, spec: RunSpec, deps: Deps
) -> AttachedSheet | ToolResult | Failure:
    """Make the file of the sheet a call names, or say why the run can't have it.

    A call that was decided about before keeps the file it had then.
    """
    before = await _file_before(session_id, call, into, deps)
    if isinstance(before, Failure):
        return before
    if before is not None:
        return AttachedSheet(into, before)
    artifacts = deps.artifacts
    if artifacts is None or not spec.artifact_types:
        return refusal_of(_NO_SHEETS_HERE)
    reader = ArtifactReader(session_id, spec.kept_here or view.kept_here, view.sent_out)
    sheet_id = str((call.call.arguments or {})[SHEET])
    head = await head_for(artifacts, sheet_id, reader, deps.log)
    if isinstance(head, ToolResult | Failure):
        return head
    # The version that was looked at, as another run may save one meanwhile.
    at = await artifacts.library.get_at(sheet_id, head.version)
    if isinstance(at, Failure):
        return at
    if at is None:
        return refusal_of(NO_SUCH.format(id=sheet_id))
    if not held_as(at, "sheet"):
        return refusal_of(_NOT_A_SHEET.format(id=sheet_id))
    return await _made(session_id, at, into, deps)


async def _file_before(
    session_id: str, call: OpenCall, into: str, deps: Deps
) -> JsonObject | None | Failure:
    # The file your yes is to, or the one the ledger has for this call. It has one
    # when a kill came after the call was begun and before its intent was in the
    # log. The sheet may be another by now, and a new file would be a new action.
    asked = None if call.request is None else call.request.payload.get(ATTACHED)
    if isinstance(asked, dict) and isinstance(file := asked.get(into), dict):
        return file
    effects = await deps.ledger.effects_of(session_id)
    if isinstance(effects, Failure):
        return effects
    key = effect_key(session_id, call.reply_seq, call.place, 0)
    for each in effects:
        if each.effect_key == key and isinstance(file := each.action.args[into], dict):
            return file
    return None


async def _made(
    session_id: str, at: ArtifactAt, into: str, deps: Deps
) -> AttachedSheet | ToolResult | Failure:
    artifacts = deps.artifacts
    assert artifacts is not None, "the sheet was read from them"
    today = deps.clock.now().astimezone(deps.zone() or UTC).date()
    made = await artifacts.excel.file_of(at, today)
    if isinstance(made, Failure):
        # A sheet that is too heavy is no failure of the service, and the model can
        # do something else.
        return refusal_of(f"{made.message} Nothing was saved.")
    kept = await deps.blobs.put(made.data, EXCEL_MEDIA_TYPE)
    if isinstance(kept, Failure):
        return kept
    versions = await artifacts.library.versions(at.head.artifact_id)
    if isinstance(versions, Failure):
        return versions
    writers = {each.by.session_id for each in versions if isinstance(each.by, ByRun)}
    read = await _events_of(sorted(writers - {session_id}), deps.log)
    if isinstance(read, Failure):
        return read
    file = HandedFile(made.name, kept).argument
    events = tuple(event for each in read for event in each)
    # Deleting a chat takes its events away and leaves what it made.
    return AttachedSheet(into, file, made.words, events, not all(read))


async def _events_of(
    sessions: Sequence[str], log: EventLog
) -> list[tuple[Event, ...]] | Failure:
    found: list[tuple[Event, ...]] = []
    for session in sessions:
        events = await log.read(session, 0)
        if isinstance(events, Failure):
            return events
        found.append(tuple(events))
    return found


def _with_file(call: ToolCallPart, file: JsonObject) -> ToolCallPart:
    # It stands where the id stood, so a card shows the arguments in their order.
    given: dict[str, JsonValue] = {}
    for name, value in (call.arguments or {}).items():
        given.update(file if name == SHEET else {name: value})
    return replace(call, arguments=given)


def _renamed(
    schema: JsonObject, name: str, new: str, described: JsonObject
) -> JsonObject:
    # In its place: a model writes the arguments in the order it reads them.
    properties, required = schema.get("properties"), schema.get("required")
    assert isinstance(properties, Mapping) and isinstance(required, list)
    return {
        **schema,
        "properties": {
            (new if each == name else each): (described if each == name else value)
            for each, value in properties.items()
        },
        "required": [new if each == name else each for each in required],
    }
