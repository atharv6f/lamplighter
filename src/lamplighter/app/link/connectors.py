"""The capability `connectors`: your connector servers and their tools, read.

A connector is one file of your connectors folder. A list reads the files,
the approved copies and the switches, and each sign-in as held; it
never calls a server. `connector.get` lists the server's live tools, as a
review does, and the service keeps what it read for an approval.

What a handler expects to fail, and what each becomes:
- No file of your folder has the name: `no_such`.
- The server does not list its tools: the answer's state is `down`, or
  `sign_in_needed` when it asked for a sign-in, and its tools are told
  against the approved copy. The state is held, and a list shows it,
  until the next call to the server.
"""

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from lamplighter.app.connector_changed import LiveRead
from lamplighter.app.connector_file import SERVER_NAME, MappingFile, server_names
from lamplighter.app.connector_review import (
    LinkFor,
    NotListed,
    live_tools,
    used_definitions,
)
from lamplighter.app.link.connector_shown import (
    ServerFiles,
    connector_record,
    connector_state,
    copy_definitions,
    named_files,
    server_files,
    tool_records,
)
from lamplighter.app.link.connectors_offered import offered_accounts
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.app.link.wire_connectors import (
    ConnectorParts,
    FolderBroker,
    SignInFound,
)
from lamplighter.ports import Failure, canonical_json
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    CollectionName,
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
            each.signed_in_since,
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
    """Give each server of your folder, and each account you could connect."""
    del params
    parts = context.own.get(ConnectorParts)
    folder = await _folder(parts)
    connectors = _all_shown(parts, folder, context.clock.now())
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    return ConnectorListReturns(
        connectors=connectors,
        offered=offered_accounts(folder.servers, folder.sign_ins, parts.sources.limits),
        rev=connectors_mark(connectors),
        at_pos=at_pos,
    )


async def connector_get(
    context: LinkContext, params: ConnectorGetParams
) -> ConnectorGetReturns | Refusal | Failure:
    """Give one server tool by tool, after listing its live tools.

    What was listed is kept until the server's next read, so an approval
    writes exactly what this answer showed.
    """
    parts = context.own.get(ConnectorParts)
    files = named_files(
        parts.own_dir, parts.store_dir, params.server, parts.sources.limits
    )
    if isinstance(files, Refusal):
        return files
    sign_in = (await _sign_ins(parts, [files])).get(files.server)
    read = await _read_live(parts, files, context.clock.now())
    called = parts.called.get(files.server)
    live = read.definitions if isinstance(read, LiveRead) else None
    definitions = copy_definitions(files) if live is None else live
    state = connector_state(files, sign_in, context.clock.now(), called, definitions)
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    return ConnectorGetReturns(
        connector=connector_record(files, state, sign_in, definitions),
        tools=tool_records(files, live, parts.sources.limits),
        at_pos=at_pos,
    )


async def live_read(
    mapping: MappingFile, broker: FolderBroker, link_for: LinkFor, now: datetime
) -> LiveRead | NotListed:
    """List a server's live tools, and keep the definition of each its rows use."""
    listed = await live_tools(mapping, broker, link_for)
    if isinstance(listed, NotListed):
        return listed
    definitions = used_definitions(mapping, listed.tools)
    if isinstance(definitions, str):
        return NotListed(definitions, sign_in_needed=False)
    return LiveRead(listed.revision, definitions, now)


async def _read_live(
    parts: ConnectorParts, files: ServerFiles, now: datetime
) -> LiveRead | NotListed | None:
    # None when the file does not read, so there is no server to call. A
    # read that fails drops what was kept, since the server is not as it
    # was shown.
    mapping = files.mapping
    found = None
    if isinstance(mapping, MappingFile):
        sources = parts.sources
        async with sources.brokers() as broker:
            found = await live_read(mapping, broker, sources.link_for, now)
    parts.hold(files, found)
    return found


async def connectors_now(parts: ConnectorParts, now: datetime) -> tuple[Connector, ...]:
    """Give each server of your folder as a list shows it, read now."""
    return _all_shown(parts, await _folder(parts), now)


@dataclass(frozen=True)
class _Folder:
    # Your folder as read once: each server's files, and its sign-in.
    servers: Sequence[ServerFiles]
    sign_ins: Mapping[str, SignInFound]


async def _folder(parts: ConnectorParts) -> _Folder:
    # A file not named as a server is never read, and `connectors list`
    # says so at the Mac.
    names = [
        name for name in server_names(parts.own_dir) if SERVER_NAME.fullmatch(name)
    ]
    limits = parts.sources.limits
    servers = [
        server_files(parts.own_dir, parts.store_dir, name, limits) for name in names
    ]
    return _Folder(servers, await _sign_ins(parts, servers))


def _all_shown(
    parts: ConnectorParts, folder: _Folder, now: datetime
) -> tuple[Connector, ...]:
    return tuple(
        _shown(parts, files, folder.sign_ins.get(files.server), now)
        for files in folder.servers
    )


def _shown(
    parts: ConnectorParts, files: ServerFiles, sign_in: SignInFound, now: datetime
) -> Connector:
    definitions = parts.definitions(files)
    called = parts.called.get(files.server)
    state = connector_state(files, sign_in, now, called, definitions)
    return connector_record(files, state, sign_in, definitions)


async def _sign_ins(
    parts: ConnectorParts, every: Sequence[ServerFiles]
) -> Mapping[str, SignInFound]:
    # Only a server whose file reads and names a sign-in has one to read.
    signing = [
        files.server
        for files in every
        if isinstance(files.mapping, MappingFile)
        and files.mapping.sign_in.kind != "none"
    ]
    return await parts.sign_ins.of(signing)


async def _connectors_rev(context: LinkContext) -> Rev:
    # A link with no connectors' parts, such as a test's, has none.
    parts = context.own.find(ConnectorParts)
    if parts is None:
        return connectors_mark(())
    return connectors_mark(await connectors_now(parts, context.clock.now()))


READS: Mapping[str, ReadHandler] = {
    "connector.list": connector_list,
    "connector.get": connector_get,
}

MARKS: Mapping[CollectionName, MarkOf] = {"connectors": _connectors_rev}
