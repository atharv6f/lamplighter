"""The act `connector.check`: one harmless call to a server, and what it found held.

The call is the act's slow step, made before its lock. A sign-in that
would end within a day is renewed first, as `connectors check` does, and
then the server lists its tools. Under the lock the service holds what
the call found: the state a list shows, the tools an approval writes,
and the sign-in's end as the Keychain has it now, so a sign-in made at
the Mac shows from then on.

What a handler expects to fail, and what each becomes:
- No file of your folder has the name: `no_such`.
- The sign-in cannot be renewed, or the server does not list its tools:
  the answer's state is `sign_in_needed` or `down`, and its line says why.
- Your file does not read: no call is made, and the line says why.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime

from lamplighter.app.connector_commands import CHECK_AHEAD
from lamplighter.app.connector_file import MappingFile
from lamplighter.app.connector_review import NotListed
from lamplighter.app.link.act_runner import ActHandler, Plan, Written
from lamplighter.app.link.connector_shown import (
    ServerFiles,
    connector_record,
    connector_state,
    named_files,
    tool_records,
    tools_hash,
)
from lamplighter.app.link.connectors import live_read
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.wire_connectors import (
    ConnectorParts,
    FolderBroker,
    LiveRead,
    SignInEnd,
)
from lamplighter.core import escaped
from lamplighter.core.link import marked
from lamplighter.ports import Failure
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import ConnectorCheckParams, ConnectorCheckReturns


@dataclass(frozen=True)
class _Found:
    # What the call found, and the line that says it. `end` is the
    # sign-in's end read after the call, for a server that signs in.
    read: LiveRead | NotListed | None
    signs_in: bool
    end: SignInEnd
    line: str


async def connector_check(
    context: LinkContext, params: ConnectorCheckParams, client: str
) -> ActHandler | Refusal | Failure:
    """Call the server once, before the lock; give the step that holds what it found.

    Renewing a sign-in is the only thing it writes, and only in the
    Keychain: the same sign-in, good for longer, which a repeat renews no
    further.
    """
    del client
    parts = context.own.get(ConnectorParts)
    files = named_files(
        parts.own_dir, parts.store_dir, params.server, parts.sources.limits
    )
    if isinstance(files, Refusal):
        return files
    mapping = files.mapping
    if not isinstance(mapping, MappingFile):
        return _holding(_Found(None, False, None, escaped(mapping)))
    async with parts.sources.brokers() as broker:
        found = await _called(parts, files, mapping, broker, context.clock.now())
    return _holding(found)


async def _called(
    parts: ConnectorParts,
    files: ServerFiles,
    mapping: MappingFile,
    broker: FolderBroker,
    now: datetime,
) -> _Found:
    server = mapping.server
    signs_in = mapping.sign_in.kind != "none"
    said = ""
    end: SignInEnd = None
    if signs_in:
        report = await broker.ensure_fresh(server, now + CHECK_AHEAD)
        said = f" {escaped(report.message)}"
        end = await broker.saved_end(server)
        if report.state in ("needs_user", "unavailable"):
            asked = report.state == "needs_user"
            line = f"{server}:{said}"
            return _Found(NotListed(line, sign_in_needed=asked), signs_in, end, line)
    read = await live_read(mapping, broker, parts.sources.link_for)
    if isinstance(read, NotListed):
        return _Found(read, signs_in, end, read.line)
    line = f"{server} listed its tools.{said}{_changed(parts, files, read)}"
    return _Found(read, signs_in, end, line)


def _changed(parts: ConnectorParts, files: ServerFiles, read: LiveRead) -> str:
    # A run calls a server only with the tools you approved, so a tool
    # the server now defines otherwise, or no longer offers, is named.
    tools = tool_records(files, read.definitions, parts.sources.limits)
    names = [tool.name for tool in tools if tool.change in ("changed", "gone")]
    if not names:
        return ""
    return (
        f" These are not as you approved them: {', '.join(names)}."
        " A run cannot call them until you approve them again."
    )


def _holding(found: _Found) -> ActHandler:
    # The step under the lock. The files are read again there, so the
    # answer is the connector as it now stands.
    async def handler(
        context: LinkContext, params: ConnectorCheckParams, client: str
    ) -> Plan | Refusal | Failure:
        del client
        parts = context.own.get(ConnectorParts)
        files = named_files(
            parts.own_dir, parts.store_dir, params.server, parts.sources.limits
        )
        if isinstance(files, Refusal):
            return files
        return Plan(
            way=Written(_held(context, parts, files, found)),
            state=tools_hash(files, parts.definitions(files)),
        )

    return handler


def _held(
    context: LinkContext, parts: ConnectorParts, files: ServerFiles, found: _Found
) -> Callable[[], Awaitable[object]]:
    async def write() -> object:
        server = files.server
        parts.hold(server, found.read)
        if found.signs_in:
            parts.ends.hold(server, found.end)
        else:
            parts.ends.forget(server)
        state = connector_state(
            files, found.end, context.clock.now(), parts.called.get(server)
        )
        return ConnectorCheckReturns(
            connector=connector_record(
                files, state, found.end, parts.definitions(files)
            ),
            line=marked(found.line, "harness"),
            at_pos=0,
        )

    return write
