"""The act `connector.check`: one harmless call to a server, and what it found held.

The call is the act's slow step, made before its lock. A sign-in that
would end within a day is renewed first, as `connectors check` does, and
then the server lists its tools. Under the lock the service holds what
the call found: the state a list shows, the tools an approval writes,
and the sign-in as the Keychain has it now, so a sign-in made at
the Mac shows from then on, and a run that waits for it goes on.

What a handler expects to fail, and what each becomes:
- No file of your folder has the name: `no_such`.
- The sign-in cannot be renewed, or the server does not list its tools:
  the answer's state is `sign_in_needed` or `down`, and its line says why.
- Your file does not read: no call is made, and the line says why.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime

from lamplighter.adapters.broker import SavedSignIn
from lamplighter.app.connector_changed import LiveRead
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
    SignInFound,
)
from lamplighter.core import escaped
from lamplighter.core.link import marked
from lamplighter.ports import Failure
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import ConnectorCheckParams, ConnectorCheckReturns


@dataclass(frozen=True)
class _Found:
    # What the call found, and the line that says it. `sign_in` is
    # the one read after the call, None for a server that needs none.
    read: LiveRead | NotListed | None
    sign_in: SignInFound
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
        return _holding(_Found(None, None, escaped(mapping)))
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
    said = ""
    sign_in: SignInFound = None
    if mapping.sign_in.kind != "none":
        report = await broker.ensure_fresh(server, now + CHECK_AHEAD)
        said = f" {escaped(report.message)}"
        sign_in = await broker.saved_sign_in(server)
        if report.state in ("needs_user", "unavailable"):
            asked = report.state == "needs_user"
            line = f"{server}:{said}"
            return _Found(NotListed(line, sign_in_needed=asked), sign_in, line)
    read = await live_read(mapping, broker, parts.sources.link_for, now)
    if isinstance(read, NotListed):
        return _Found(read, sign_in, read.line)
    line = f"{server} listed its tools.{said}{_changed(parts, files, read)}"
    return _Found(read, sign_in, line)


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
        parts.hold(files, found.read)
        if found.sign_in is None:
            parts.sign_ins.forget(server)
        else:
            parts.sign_ins.hold(server, found.sign_in)
        if isinstance(found.sign_in, SavedSignIn):
            parts.sign_in_seen()
        definitions = parts.definitions(files)
        called = parts.called.get(server)
        now = context.clock.now()
        state = connector_state(files, found.sign_in, now, called, definitions)
        return ConnectorCheckReturns(
            connector=connector_record(files, state, found.sign_in, definitions),
            line=marked(found.line, "harness"),
            at_pos=0,
        )

    return write
