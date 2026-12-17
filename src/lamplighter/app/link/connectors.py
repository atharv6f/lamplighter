"""The capability `connectors`: your connector servers and their tools, read.

A connector is one file of your connectors folder. A list reads the files,
the approved copies and the switches, and each sign-in's end as held; it
never calls a server. `connector.get` lists the server's live tools, as a
review does, and the service keeps what it read for an approval.

What a handler expects to fail, and what each becomes:
- No file of your folder has the name: `no_such`.
- The server does not list its tools: the answer's state is `down`, or
  `sign_in_needed` when it asked for a sign-in, and its tools are told
  against the approved copy.
"""

import hashlib
from collections.abc import Mapping, Sequence
from datetime import datetime

from lamplighter.app.connector_file import SERVER_NAME, MappingFile, server_names
from lamplighter.app.connector_review import NotListed, live_tools, used_definitions
from lamplighter.app.link.connector_shown import (
    ServerFiles,
    connector_record,
    connector_state,
    copy_definitions,
    server_files,
    tool_records,
)
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.wire_connectors import ConnectorParts, LiveRead, SignInEnd
from lamplighter.core import escaped
from lamplighter.ports import Failure, canonical_json
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    Connector,
    ConnectorGetParams,
    ConnectorGetReturns,
    ConnectorListParams,
    ConnectorListReturns,
    Rev,
)


def connectors_mark(connectors: Sequence[Connector]) -> Rev:
    """Give the mark of the connectors: each one's record as it is shown."""
    shown = [
        [
            each.server,
            each.state,
            each.sign_in_ends,
            each.approved_at,
            each.tools,
            each.tools_hash,
        ]
        for each in connectors
    ]
    return hashlib.sha256(canonical_json(shown).encode("utf-8")).hexdigest()


async def connector_list(
    context: LinkContext, params: ConnectorListParams
) -> ConnectorListReturns | Failure:
    """Give each server of your folder, and whether it can be used."""
    del params
    connectors = await _connectors(context.own.get(ConnectorParts), context.clock.now())
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    return ConnectorListReturns(
        connectors=connectors, rev=connectors_mark(connectors), at_pos=at_pos
    )


async def connector_get(
    context: LinkContext, params: ConnectorGetParams
) -> ConnectorGetReturns | Refusal | Failure:
    """Give one server tool by tool, after listing its live tools.

    What was listed is kept until the server's next read, so an approval
    writes exactly what this answer showed.
    """
    parts = context.own.get(ConnectorParts)
    server = params.server
    if SERVER_NAME.fullmatch(server) is None or server not in server_names(
        parts.own_dir
    ):
        return refusal("no_such", f"No connector is named {escaped(server)}.")
    files = server_files(parts.own_dir, parts.store_dir, server, parts.sources.limits)
    end = (await _ends(parts, [files])).get(server)
    state = connector_state(files, end, context.clock.now())
    read = await _read_live(parts, files)
    if isinstance(read, NotListed):
        state = "sign_in_needed" if read.sign_in_needed else "down"
    live = read.definitions if isinstance(read, LiveRead) else None
    definitions = copy_definitions(files) if live is None else live
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    return ConnectorGetReturns(
        connector=connector_record(files, state, end, definitions),
        tools=tool_records(files, live, parts.sources.limits),
        at_pos=at_pos,
    )


async def _read_live(
    parts: ConnectorParts, files: ServerFiles
) -> LiveRead | NotListed | None:
    # None when the file does not read, so there is no server to call. A
    # read that fails drops what was kept, since the server is not as it
    # was shown.
    mapping = files.mapping
    if not isinstance(mapping, MappingFile):
        return None
    parts.live.pop(files.server, None)
    sources = parts.sources
    async with sources.brokers() as broker:
        listed = await live_tools(mapping, broker, sources.link_for)
    if isinstance(listed, NotListed):
        return listed
    definitions = used_definitions(mapping, listed.tools)
    if isinstance(definitions, str):
        return NotListed(definitions, sign_in_needed=False)
    read = LiveRead(listed.revision, definitions)
    parts.live[files.server] = read
    return read


async def _connectors(parts: ConnectorParts, now: datetime) -> tuple[Connector, ...]:
    # A file not named as a server is never read, and `connectors list`
    # says so at the Mac.
    names = [
        name for name in server_names(parts.own_dir) if SERVER_NAME.fullmatch(name)
    ]
    limits = parts.sources.limits
    every = [
        server_files(parts.own_dir, parts.store_dir, name, limits) for name in names
    ]
    ends = await _ends(parts, every)
    return tuple(_shown(parts, files, ends.get(files.server), now) for files in every)


def _shown(
    parts: ConnectorParts, files: ServerFiles, end: SignInEnd, now: datetime
) -> Connector:
    kept = parts.live.get(files.server)
    definitions = copy_definitions(files) if kept is None else kept.definitions
    return connector_record(files, connector_state(files, end, now), end, definitions)


async def _ends(
    parts: ConnectorParts, every: Sequence[ServerFiles]
) -> Mapping[str, SignInEnd]:
    # Only a server whose file reads and names a sign-in has one to read.
    signing = [
        files.server
        for files in every
        if isinstance(files.mapping, MappingFile)
        and files.mapping.sign_in.kind != "none"
    ]
    return await parts.ends.of(signing)


READS: Mapping[str, ReadHandler] = {
    "connector.list": connector_list,
    "connector.get": connector_get,
}
