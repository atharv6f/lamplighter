"""The connectors' acts: add, approve, switch a tool, sign out, remove.

Each act changes what the next run is given, so after its write the
service builds its connectors again; a run under way keeps its tools.

`connector.check` is listed here too; it has its own file, since it calls
the server before the lock and changes nothing a run is given.

What a handler expects to fail, and what each becomes:
- No file of your folder has the name, no row of it the tool's, or no
  account on offer the name to add: `no_such`.
- The tools differ from the ones `connector.get` last showed, or the
  service holds no read of them, as after a restart: `changed_since_shown`.
- Your file does not read, does not fit the tools shown, or the list of
  tools switched off does not read: `bad_request`, with its line.
- The Keychain refuses a sign-out: `bad_request`, with its words, and
  nothing is removed.
"""

from collections.abc import Awaitable, Callable, Mapping

from lamplighter.app.connector_approval import approved
from lamplighter.app.connector_changed import LiveRead
from lamplighter.app.connector_file import (
    MappedRow,
    MappingFile,
    add_mapping,
    server_names,
    set_mapping_aside,
)
from lamplighter.app.connector_offers import offer_named, offered_bytes
from lamplighter.app.connector_save import (
    drop_approval,
    rows_new_since,
    save_approval,
)
from lamplighter.app.connector_switches import write_switched_off
from lamplighter.app.link.act_runner import (
    ActRow,
    Plan,
    Prepared,
    Unchanged,
    Written,
)
from lamplighter.app.link.connector_check import connector_check
from lamplighter.app.link.connector_shown import (
    ServerFiles,
    allows_line,
    named_files,
    tool_records,
    tools_hash,
)
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.wire_connectors import ConnectorParts
from lamplighter.core import escaped
from lamplighter.core.link import Difference, marked
from lamplighter.ports import Failure, utc_text
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    ConnectorAddParams,
    ConnectorAddReturns,
    ConnectorApproveParams,
    ConnectorApproveReturns,
    ConnectorRemoveParams,
    ConnectorRemoveReturns,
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
    approved before is saved off, but where `off` says which rows are: then
    each of the others is on.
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
    mapping, were_off = usable
    unknown = set(params.off or ()) - {row.model_name for row in mapping.rows}
    if unknown:
        return refusal(
            "no_such", f"{files.server} has no tool named {escaped(min(unknown))}."
        )
    fits = approved(mapping, read.definitions)
    if isinstance(fits, str):
        return refusal("bad_request", fits)
    before = were_off | rows_new_since(files.copy, mapping, limits)
    off = before if params.off is None else frozenset(params.off)
    tools = tool_records(files, read.definitions, limits)
    return Plan(
        way=Written(
            _approved(context, parts, files, read, off if off != were_off else None)
        ),
        state=params.tools_hash,
        statement=_first_lines(files.server, tools, off)
        if files.copy is None
        else _approve_lines(files.server, tools, before, off),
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


async def connector_add(
    context: LinkContext, params: ConnectorAddParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan writing the shipped file of an account on offer into your folder.

    It asks for no yes, since no run is given anything of a server before
    you approve its tools. A file of that name there already is yours, and
    is left as it is.
    """
    del client
    parts = context.own.get(ConnectorParts)
    offer = offer_named(params.server)
    if offer is None:
        return refusal(
            "no_such", f"Lamplighter offers no account named {escaped(params.server)}."
        )
    if offer.server in server_names(parts.own_dir):
        return Unchanged(ConnectorAddReturns(at_pos=0))

    async def write() -> object:
        # An approval left by a file you deleted by hand is not one of this.
        drop_approval(parts.store_dir, offer.server)
        add_mapping(parts.own_dir, offer.server, offered_bytes(offer))
        # What was held is of a file of this name from before.
        parts.forget(offer.server)
        return ConnectorAddReturns(at_pos=0)

    return Plan(way=Written(write), state=f"{offer.server} is not there")


async def connector_remove(
    context: LinkContext, params: ConnectorRemoveParams, client: str
) -> Plan | Refusal | Failure:
    """Plan signing a server out, dropping its approval and setting its file aside.

    The file goes last, so a repeat after a kill still finds the server
    and finishes the rest.
    """
    del client
    parts = context.own.get(ConnectorParts)
    files = named_files(
        parts.own_dir, parts.store_dir, params.server, parts.sources.limits
    )
    if isinstance(files, Refusal):
        return files

    async def write() -> object:
        refused = await _sign_out(parts, files)
        if refused is not None:
            return refused
        drop_approval(parts.store_dir, files.server)
        set_mapping_aside(parts.own_dir, files.server)
        parts.forget(files.server)
        await parts.changed()
        return ConnectorRemoveReturns(at_pos=0)

    return Plan(way=Written(write), state=tools_hash(files, parts.definitions(files)))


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
    off: frozenset[str] | None,
) -> Callable[[], Awaitable[object]]:
    async def write() -> object:
        assert files.text is not None, "a usable file has bytes"
        approved_at = utc_text(context.clock.now())
        if off is not None:
            # Before the copy, as a kill between the two must not leave a tool
            # in use that you left off.
            write_switched_off(parts.store_dir, files.server, off)
        unsaved = save_approval(
            parts.store_dir,
            files.server,
            files.text,
            read.revision,
            read.definitions,
            approved_at,
            new_rows=frozenset(),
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
        refused = await _sign_out(parts, files)
        if refused is not None:
            return refused
        await parts.changed()
        return ConnectorSignOutReturns(at_pos=0)

    return write


async def _sign_out(parts: ConnectorParts, files: ServerFiles) -> Refusal | None:
    mapping = files.mapping
    async with parts.sources.brokers() as broker:
        if isinstance(mapping, MappingFile):
            written = await broker.sign_out(files.server)
        else:
            written = await broker.sign_out_unread(files.server)
    # Read again whatever the removal gave, so the list shows what is
    # kept. A server found down before is now first of all signed out.
    parts.sign_ins.forget(files.server)
    parts.called.pop(files.server, None)
    if isinstance(written, Failure):
        return refusal("bad_request", escaped(written.message))
    return None


def _first_lines(
    server: str, tools: tuple[ConnectorTool, ...], off: frozenset[str]
) -> tuple[MarkedText, ...]:
    # Every tool is new, so they are named by what a run does with them, and
    # not in a line or two each, which nobody reads to the end.
    lines = [
        f"Let your chats use {_title(server)}?",
        "A job can only use the tools its brief names.",
        *_given_lines(server, tools, off),
    ]
    return tuple(marked(line, "harness") for line in lines)


def _approve_lines(
    server: str,
    tools: tuple[ConnectorTool, ...],
    before: frozenset[str],
    off: frozenset[str],
) -> tuple[MarkedText, ...]:
    # `before` is what would be off had you said nothing: the tools off now
    # and the new ones.
    now_on = before - off
    news = [tool for tool in tools if tool.change != "same"]
    kept = [tool for tool in tools if tool.change == "same" and tool.name in now_on]
    lines = [f"Let your chats use {_title(server)} with these changes?"]
    for label, named in (
        ("New", [tool for tool in news if tool.change == "new"]),
        ("Changed", [tool for tool in news if tool.change != "new"]),
        ("Turned on", kept),
    ):
        if named:
            lines.append(f"{label}: {_named(server, named)}.")
    lines += _given_lines(server, (*news, *kept), off)
    return tuple(marked(line, "harness") for line in lines)


def _given_lines(
    server: str, tools: tuple[ConnectorTool, ...], off: frozenset[str]
) -> list[str]:
    """Say what a run may do with the tools: by itself, after asking, or not at all."""
    given = [tool for tool in tools if tool.name not in off]
    reads = [tool for tool in given if tool.action_class == "read"]
    changes = [tool for tool in given if tool.action_class != "read"]
    left = [tool for tool in tools if tool.name in off]
    lines: list[str] = []
    if reads:
        lines.append(f"Without asking you: {_named(server, reads)}.")
    if changes:
        lines.append(
            "Asking you first, unless one of your rules allows it:"
            f" {', '.join(_with_who_sees(server, tool) for tool in changes)}."
        )
    if left:
        lines.append(f"Turned off: {_named(server, left)}.")
    return lines


def _title(server: str) -> str:
    offer = offer_named(server)
    return server if offer is None else offer.title


def _named(server: str, tools: list[ConnectorTool]) -> str:
    return ", ".join(_plain_name(server, tool) for tool in tools)


def _plain_name(server: str, tool: ConnectorTool) -> str:
    return tool.name.removeprefix(f"{server}__").replace("_", " ")


def _with_who_sees(server: str, tool: ConnectorTool) -> str:
    seen = " (others can see it)" if tool.seen_by_others else ""
    return _plain_name(server, tool) + seen


def _switch_lines(server: str, row: MappedRow) -> tuple[MarkedText, ...]:
    return (
        marked(f"Switch {row.model_name} of {server} on.", "harness"),
        marked(allows_line(row), "harness"),
    )


ACTS: Mapping[str, ActRow] = {
    "connector.add": ActRow(handler=connector_add),
    "connector.approve": ActRow(handler=connector_approve),
    "connector.set_tool": ActRow(handler=connector_set_tool),
    "connector.sign_out": ActRow(handler=connector_sign_out),
    "connector.remove": ActRow(handler=connector_remove),
    "connector.check": ActRow(handler=Prepared(connector_check)),
}
