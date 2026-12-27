"""A connector as the owner link shows it: its state, its tools, and the hash of both.

Everything here is read from your connectors folder and the store, and
from a server's live tools when they were read. Nothing calls a server.

A tool is one row of your file. How it differs from the approved copy:
- `new`: the copy's file has no row of its name, or there is no copy, or
  the copy's file no longer reads under today's settings, so no row of it
  can be said to be the same. A new row is what an approval saves off.
- `gone`: the server's live list was read and it no longer offers the
  row's tool, or the tool its undo calls.
- `changed`: the row differs from the copy's row of the same name, or a
  tool it calls is defined otherwise than in the copy.
- `same`: none of those. With no live list read, the copy's definitions
  stand in for the server's, so no row is `gone` or changed by the server.
"""

import difflib
import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from lamplighter.adapters.broker import SavedSignIn
from lamplighter.app.connector_approval import (
    ApprovedCopy,
    approved,
    copy_path,
    read_copy,
)
from lamplighter.app.connector_file import (
    FileLimits,
    MappedRow,
    MappingFile,
    mapping_bytes,
    read_mapping,
    server_names,
)
from lamplighter.app.connector_save import rows_before
from lamplighter.app.connector_switches import read_switched_off
from lamplighter.core import CLASS_WORDS, escaped
from lamplighter.core.link import marked, marked_up_to_limit
from lamplighter.ports import (
    Failure,
    JsonObject,
    canonical_json,
    is_account_id,
    utc_text,
)
from lamplighter.ports import definition_hash as tool_hash
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    Connector,
    ConnectorState,
    ConnectorTool,
    Hash,
    MarkedText,
    ToolChange,
)


@dataclass(frozen=True)
class ServerFiles:
    """What your folder and the store hold of one server, read at one time.

    `text` is your file's bytes, or None when it is not there to read.
    `mapping` is the file read, or the line that says why it does not.
    `copy` is the approved copy, None when there is none, or the line that
    says it does not read. `off` is the tools switched off, or the line
    that says the list does not read.
    """

    server: str
    text: bytes | None
    mapping: MappingFile | str
    copy: ApprovedCopy | None | str
    off: frozenset[str] | str


def server_files(
    own_dir: str, store_dir: str, server: str, limits: FileLimits
) -> ServerFiles:
    """Read a server's file, its approved copy and its switches."""
    try:
        text = mapping_bytes(own_dir, server)
    except OSError as error:
        text = f"{server}: its file could not be read: {error.strerror}"
    if isinstance(text, str):
        found: tuple[bytes | None, MappingFile | str] = (None, text)
    else:
        found = (text, read_mapping(server, text, limits))
    return ServerFiles(
        server, found[0], found[1], _copy(store_dir, server), _off(store_dir, server)
    )


def named_files(
    own_dir: str, store_dir: str, server: str, limits: FileLimits
) -> ServerFiles | Refusal:
    """Read the files of the server a call names, or refuse a name no file has."""
    if not is_account_id(server) or server not in server_names(own_dir):
        return refusal("no_such", f"No connector is named {escaped(server)}.")
    return server_files(own_dir, store_dir, server, limits)


def connector_state(
    files: ServerFiles,
    sign_in: SavedSignIn | Failure | None,
    now: datetime,
    called: ConnectorState | None,
    definitions: Mapping[str, JsonObject],
) -> ConnectorState:
    """Give whether the server can be used, by its files, its sign-in and its calls.

    `called` is what the last call to the server found when it did not
    list its tools, else None. It stands over all but a file held back:
    a server that does not answer can be neither approved nor used, and
    a file held back is yours to fix before any call matters. A sign-in
    comes before the first approval, since most servers list their tools
    only to someone signed in.

    `definitions` are the live list's when one was read, else the
    approved copy's. A server that defines a tool otherwise than you
    approved is held back: a run refuses it, and an approval would cover
    the changed tool, so you look at the change before you allow anything.
    """
    if files.copy is not None and not _usable(files):
        return "held_back"
    if called is not None:
        return called
    # A sign-in that cannot be read from the Keychain cannot be used
    # either, so it is one more way of needing one.
    if isinstance(sign_in, Failure) or (
        sign_in is not None and sign_in.ends is not None and sign_in.ends <= now
    ):
        return "sign_in_needed"
    if files.copy is None:
        return "not_approved"
    return "ready" if same_as_approved(files, definitions) else "held_back"


def same_as_approved(files: ServerFiles, definitions: Mapping[str, JsonObject]) -> bool:
    """Say whether each definition is as in the approved copy, with none missing.

    With no copy to compare with, nothing differs from it.
    """
    if not isinstance(files.copy, ApprovedCopy):
        return True
    return files.copy.hashes == {
        name: tool_hash(tool) for name, tool in definitions.items()
    }


def connector_record(
    files: ServerFiles,
    state: ConnectorState,
    sign_in: SavedSignIn | Failure | None,
    definitions: Mapping[str, JsonObject],
) -> Connector:
    """Give the server's record, with the hash of its tools as `definitions` say."""
    mapping, copy = files.mapping, files.copy
    saved = sign_in if isinstance(sign_in, SavedSignIn) else None
    ends = None if saved is None else saved.ends
    return Connector(
        server=files.server,
        state=state,
        signed_in_since=None if saved is None else utc_text(saved.since),
        sign_in_ends=None if ends is None else utc_text(ends),
        approved_at=copy.approved_at if isinstance(copy, ApprovedCopy) else None,
        tools=len(mapping.rows) if isinstance(mapping, MappingFile) else 0,
        tools_hash=tools_hash(files, definitions),
    )


def tools_hash(files: ServerFiles, definitions: Mapping[str, JsonObject]) -> Hash:
    """Give the hash of the tools as the owner is shown them.

    It covers your file's bytes, the hash of each definition its rows use,
    and the tools switched off. The definitions are the live list's when
    one was read, else the approved copy's.
    """
    shown = {
        "file": None if files.text is None else hashlib.sha256(files.text).hexdigest(),
        "definitions": {name: tool_hash(tool) for name, tool in definitions.items()},
        "off": files.off if isinstance(files.off, str) else sorted(files.off),
    }
    return hashlib.sha256(canonical_json(shown).encode("utf-8")).hexdigest()


def copy_definitions(files: ServerFiles) -> Mapping[str, JsonObject]:
    """Give the definitions of the approved copy, or none when there is no copy."""
    return files.copy.definitions if isinstance(files.copy, ApprovedCopy) else {}


def tool_records(
    files: ServerFiles,
    live: Mapping[str, JsonObject] | None,
    limits: FileLimits,
) -> tuple[ConnectorTool, ...]:
    """Give each row of your file as a tool, in the file's order.

    `live` is each definition the rows use from the server's live list,
    or None when the list was not read.
    """
    mapping = files.mapping
    if not isinstance(mapping, MappingFile):
        return ()
    copy = files.copy if isinstance(files.copy, ApprovedCopy) else None
    before = rows_before(files.copy, limits)
    now = copy_definitions(files) if live is None else live
    off: frozenset[str] = frozenset() if isinstance(files.off, str) else files.off
    return tuple(
        _tool(row, _change(row, before, copy, live), now, copy, off)
        for row in mapping.rows
    )


def _tool(
    row: MappedRow,
    change: ToolChange,
    now: Mapping[str, JsonObject],
    copy: ApprovedCopy | None,
    off: frozenset[str],
) -> ConnectorTool:
    said = _description(now.get(row.server_tool))
    was = None if copy is None else _description(copy.definitions.get(row.server_tool))
    return ConnectorTool(
        name=row.model_name,
        server_tool=row.server_tool,
        action_class=row.action_class,
        seen_by_others=row.seen_by_others,
        can_undo=row.undo is not None,
        on=row.model_name not in off,
        change=change,
        allows=marked(allows_line(row), "harness"),
        description=marked(said, "outside"),
        approved_description=None
        if was is None or was == said
        else marked(was, "outside"),
        other_changes=_other_changes(row, now, copy) if change == "changed" else None,
    )


def _other_changes(
    row: MappedRow, now: Mapping[str, JsonObject], copy: ApprovedCopy | None
) -> MarkedText | None:
    """Give what the server changed in the row's tools beside the words shown.

    The words of an input reach the model too, so a change there is shown
    as one of the tool's own words is. A tool that its undo calls has no
    other place on the page, so its words are part of the change here.
    """
    if copy is None:
        return None
    # A row edited to name another tool has one the copy does not hold, all
    # of it new.
    lines = _definition_diff(
        _without_words(copy.definitions.get(row.server_tool, {})),
        _without_words(now.get(row.server_tool, {})),
    )
    if row.undo is not None:
        undo = row.undo.tool
        lines += _definition_diff(copy.definitions.get(undo, {}), now.get(undo, {}))
    return marked_up_to_limit("\n".join(lines), "outside", None) if lines else None


def _without_words(tool: JsonObject) -> JsonObject:
    return {key: value for key, value in tool.items() if key != "description"}


def _definition_diff(before: JsonObject, now: JsonObject) -> list[str]:
    # The first two lines name the files compared, and there are none here.
    return list(
        difflib.unified_diff(_json_lines(before), _json_lines(now), lineterm="")
    )[2:]


def _json_lines(value: JsonObject) -> list[str]:
    # Every character as it is, so the marking of the text finds and names
    # the ones nobody can see.
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False).split("\n")


def _change(
    row: MappedRow,
    before: Mapping[str, MappedRow] | None,
    copy: ApprovedCopy | None,
    live: Mapping[str, JsonObject] | None,
) -> ToolChange:
    if copy is None or before is None or row.model_name not in before:
        return "new"
    called = [row.server_tool] + ([] if row.undo is None else [row.undo.tool])
    if live is not None and any(tool not in live for tool in called):
        return "gone"
    if before[row.model_name] != row:
        return "changed"
    if live is not None and any(
        copy.hashes.get(tool) != tool_hash(live[tool]) for tool in called
    ):
        return "changed"
    return "same"


def allows_line(row: MappedRow) -> str:
    """Give what having the row on allows, in the harness's own words."""
    seen = "seen by others" if row.seen_by_others else "not seen by others"
    undo = (
        "your file gives a way to put it back" if row.undo else "nothing puts it back"
    )
    return (
        f"With it on, a run may call {row.model_name}:"
        f" {CLASS_WORDS[row.action_class]}, {seen}; {undo}."
    )


def _description(tool: JsonObject | None) -> str:
    said = None if tool is None else tool.get("description")
    return said if isinstance(said, str) else ""


def _usable(files: ServerFiles) -> bool:
    # As the start reads it: the file reads, matches its copy, passes the
    # fourth check on the copy's definitions, and its switches read.
    mapping, copy, text = files.mapping, files.copy, files.text
    if not isinstance(mapping, MappingFile) or not isinstance(copy, ApprovedCopy):
        return False
    if text is None or hashlib.sha256(text).hexdigest() != copy.file_sha256:
        return False
    if isinstance(files.off, str):
        return False
    return not isinstance(approved(mapping, copy.definitions), str)


def _copy(store_dir: str, server: str) -> ApprovedCopy | None | str:
    path = copy_path(store_dir, server)
    try:
        text = path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as error:
        return f"{server}: its approved copy could not be read: {error.strerror}"
    found = read_copy(server, text)
    return found if found is not None else f"{server}: its approved copy does not read"


def _off(store_dir: str, server: str) -> frozenset[str] | str:
    try:
        return read_switched_off(store_dir, server)
    except OSError as error:
        return f"{server}: its switches could not be read: {error.strerror}"
