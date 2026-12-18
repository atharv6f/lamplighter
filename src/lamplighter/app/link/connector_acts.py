"""The connectors' acts: approve a server's tools, switch one, sign a server out.

Each act changes what the next run is given, so after its write the
service builds its connectors again; a run under way keeps its tools.

`connector.check` is listed here too; it has its own file, since it calls
the server before the lock and changes nothing a run is given.

What a handler expects to fail, and what each becomes:
- No file of your folder has the name, or no row of it the tool's: `no_such`.
- The tools differ from the ones `connector.get` last showed, or the
  service holds no read of them, as after a restart: `changed_since_shown`.
- Your file does not read, does not fit the tools shown, or the list of
  tools switched off does not read: `bad_request`, with its line.
- The Keychain refuses a sign-out: `bad_request`, with its words.
"""

from collections.abc import Awaitable, Callable, Mapping

from lamplighter.app.connector_approval import approved
from lamplighter.app.connector_file import MappedRow, MappingFile
from lamplighter.app.connector_save import rows_new_since, save_approval
from lamplighter.app.connector_switches import write_switched_off
from lamplighter.app.link.act_runner import ActRow, Plan, Prepared, Written
from lamplighter.app.link.connector_check import connector_check
from lamplighter.app.link.connector_shown import (
    ServerFiles,
    allows_line,
    named_files,
    tool_records,
    tools_hash,
)
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.wire_connectors import ConnectorParts, LiveRead
from lamplighter.core import escaped
from lamplighter.core.link import Difference, marked
from lamplighter.ports import Failure, utc_text
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    ConnectorApproveParams,
    ConnectorApproveReturns,
    ConnectorSetToolParams,
    ConnectorSetToolReturns,
    ConnectorSignOutParams,
    ConnectorSignOutReturns,
    ConnectorTool,
    MarkedText,
)

_CHANGED = "The connector's tools changed since you were shown them. Read it again."


async def connector_approve(
    context: LinkContext, params: ConnectorApproveParams, client: str
) -> Plan | Refusal | Failure:
    """Plan writing the approved copy from the tools `connector.get` showed.

    The server is never called here: the copy holds the definitions the
    service kept for the hash you were shown. A row new since the copy you
    approved before is saved off.
    """
    del client
    parts = context.own.get(ConnectorParts)
    limits = parts.sources.limits
    files = named_files(parts.own_dir, parts.store_dir, params.server, limits)
    if isinstance(files, Refusal):
        return files
    read = parts.live.get(files.server)
    if read is None or tools_hash(files, read.definitions) != params.tools_hash:
        return refusal("changed_since_shown", _CHANGED)
    usable = _usable(files)
    if isinstance(usable, Refusal):
        return usable
    mapping = usable[0]
    fits = approved(mapping, read.definitions)
    if isinstance(fits, str):
        return refusal("bad_request", fits)
    new_rows = rows_new_since(files.copy, mapping, limits)
    tools = tool_records(files, read.definitions, limits)
    return Plan(
        way=Written(_approved(context, parts, files, read, new_rows)),
        state=params.tools_hash,
        statement=_approve_lines(
            files.server, tools, new_rows, first=files.copy is None
        ),
        why="adds_power",
    )


async def connector_set_tool(
    context: LinkContext, params: ConnectorSetToolParams, client: str
) -> Plan | Refusal | Failure:
    """Plan switching one row of a server on or off, in the store's list.

    Off takes power away and is done at once. On is strong, and its
    challenge is the look at what the tool allows.
    """
    del client
    parts = context.own.get(ConnectorParts)
    files = named_files(
        parts.own_dir, parts.store_dir, params.server, parts.sources.limits
    )
    if isinstance(files, Refusal):
        return files
    usable = _usable(files)
    if isinstance(usable, Refusal):
        return usable
    mapping, off = usable
    row = next((row for row in mapping.rows if row.model_name == params.tool), None)
    if row is None:
        return refusal(
            "no_such", f"{files.server} has no tool named {escaped(params.tool)}."
        )
    was_on = row.model_name not in off
    after = off - {row.model_name} if params.on else off | {row.model_name}
    # A switch already where it is asked to be changes nothing, and is done.
    differences = () if was_on == params.on else (Difference("on", was_on, params.on),)
    return Plan(
        way=Written(_switched(parts, files.server, after)),
        state=tools_hash(files, parts.definitions(files)),
        differences=differences,
        statement=_switch_lines(files.server, row),
    )


async def connector_sign_out(
    context: LinkContext, params: ConnectorSignOutParams, client: str
) -> Plan | Refusal | Failure:
    """Plan removing the server's sign-in from the Keychain.

    A server whose file does not read is signed out too, as the command
    does. One with no sign-in kept is signed out already, so a repeat
    after a kill ends the same.
    """
    del client
    parts = context.own.get(ConnectorParts)
    files = named_files(
        parts.own_dir, parts.store_dir, params.server, parts.sources.limits
    )
    if isinstance(files, Refusal):
        return files
    return Plan(
        way=Written(_signed_out(parts, files)),
        state=tools_hash(files, parts.definitions(files)),
    )


def _usable(files: ServerFiles) -> tuple[MappingFile, frozenset[str]] | Refusal:
    # The file and the tools switched off. An act on a file that does not
    # read, or whose switches do not, would write what you were not shown.
    if not isinstance(files.mapping, MappingFile):
        return refusal("bad_request", escaped(files.mapping))
    if isinstance(files.off, str):
        return refusal("bad_request", escaped(files.off))
    return files.mapping, files.off


def _approved(
    context: LinkContext,
    parts: ConnectorParts,
    files: ServerFiles,
    read: LiveRead,
    new_rows: frozenset[str],
) -> Callable[[], Awaitable[object]]:
    async def write() -> object:
        assert files.text is not None, "a usable file has bytes"
        approved_at = utc_text(context.clock.now())
        unsaved = save_approval(
            parts.store_dir,
            files.server,
            files.text,
            read.revision,
            read.definitions,
            approved_at,
            new_rows,
        )
        if unsaved is not None:
            return refusal("bad_request", escaped(unsaved))
        await parts.changed()
        return ConnectorApproveReturns(at_pos=0)

    return write


def _switched(
    parts: ConnectorParts, server: str, off: frozenset[str]
) -> Callable[[], Awaitable[object]]:
    async def write() -> object:
        write_switched_off(parts.store_dir, server, off)
        await parts.changed()
        return ConnectorSetToolReturns(at_pos=0)

    return write


def _signed_out(
    parts: ConnectorParts, files: ServerFiles
) -> Callable[[], Awaitable[object]]:
    async def write() -> object:
        async with parts.sources.brokers() as broker:
            if isinstance(files.mapping, MappingFile):
                written = await broker.sign_out(files.server)
            else:
                written = await broker.sign_out_unread(files.server)
        # Read again whatever the removal gave, so the list shows what is
        # kept. A server found down before is now first of all signed out.
        parts.ends.forget(files.server)
        parts.called.pop(files.server, None)
        if isinstance(written, Failure):
            return refusal("bad_request", escaped(written.message))
        await parts.changed()
        return ConnectorSignOutReturns(at_pos=0)

    return write


def _approve_lines(
    server: str, tools: tuple[ConnectorTool, ...], new_rows: frozenset[str], first: bool
) -> tuple[MarkedText, ...]:
    lines = [
        marked(f"Approve the tools of {server} as you were shown them.", "harness")
    ]
    for tool in tools:
        if tool.change == "same":
            continue
        said = "new" if tool.change == "new" else "changed"
        kept = ", and stays off until you switch it on" if tool.name in new_rows else ""
        lines.append(marked(f"{tool.name} is {said}{kept}.", "harness"))
        if tool.allows is not None:
            lines.append(tool.allows)
    if first:
        lines.append(
            marked("This is its first approval, so each tool is saved on.", "harness")
        )
    return tuple(lines)


def _switch_lines(server: str, row: MappedRow) -> tuple[MarkedText, ...]:
    return (
        marked(f"Switch {row.model_name} of {server} on.", "harness"),
        marked(allows_line(row), "harness"),
    )


ACTS: Mapping[str, ActRow] = {
    "connector.approve": ActRow(handler=connector_approve),
    "connector.set_tool": ActRow(handler=connector_set_tool),
    "connector.sign_out": ActRow(handler=connector_sign_out),
    "connector.check": ActRow(handler=Prepared(connector_check)),
}
