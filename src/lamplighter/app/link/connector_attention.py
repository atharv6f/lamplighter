"""The connectors' sources of the attention list: a server held back, a sign-in to make.

Both are read from what a list shows and from what waits, so they never
call a server.
"""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from lamplighter.app.connector_approval import copy_path
from lamplighter.app.connector_file import mapping_path
from lamplighter.app.connector_switches import switches_path
from lamplighter.app.link.connectors import connectors_now
from lamplighter.app.link.context import AttentionSource, LinkContext
from lamplighter.app.link.sign_in_waits import held_up_by_sign_ins
from lamplighter.app.link.wire_connectors import ConnectorParts
from lamplighter.core.link import marked
from lamplighter.ports import Failure, utc_text
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import AttentionEntry, Connector, HeldUp

# How long before a sign-in ends it needs you: a week, as the spec says.
ENDING_AHEAD = timedelta(days=7)


async def connectors_held_back(
    context: LinkContext,
) -> Sequence[AttentionEntry] | Failure:
    """Give an entry for each server held back until you look at it again."""
    parts = context.own.find(ConnectorParts)
    if parts is None:
        return ()
    now = context.clock.now()
    shown = await connectors_now(parts, now)
    return tuple(
        _held_back(parts, each, now) for each in shown if each.state == "held_back"
    )


async def sign_ins_needed(context: LinkContext) -> Sequence[AttentionEntry] | Failure:
    """Give an entry for each sign-in that is ending, has ended or holds work up.

    A server can refuse a sign-in whose end nobody knew, or before its end,
    so work that waits for one is an entry whatever the sign-in's end says.
    One account has one entry, however much waits for it.
    """
    parts = context.own.find(ConnectorParts)
    if parts is None:
        return ()
    now = context.clock.now()
    waits = await held_up_by_sign_ins(context)
    if isinstance(waits, Failure):
        return waits
    entries: list[AttentionEntry] = []
    for each in await connectors_now(parts, now):
        held_up = waits.get(each.server)
        if held_up:
            entries.append(_holding_up(each, held_up))
        elif each.sign_in_ends is not None:
            end = datetime.fromisoformat(each.sign_in_ends)
            if end - ENDING_AHEAD <= now:
                entries.append(_ending(each, end, now))
    return tuple(entries)


def _held_back(
    parts: ConnectorParts, connector: Connector, now: datetime
) -> AttentionEntry:
    server = connector.server
    line = (
        f"{_called(connector)} is held back: its tools, your file, its approved copy"
        " or your answers changed. Look at its tools and approve them again."
    )
    return AttentionEntry(
        id=f"connector_held_back:{server}",
        kind="connector_held_back",
        since=utc_text(_last_change(parts, server, now)),
        line=marked(line, "harness"),
        connector=server,
        account=_called(connector),
    )


def _last_change(parts: ConnectorParts, server: str, now: datetime) -> datetime:
    files = parts.files_of(server)
    changed = None if isinstance(files, Refusal) else parts.changed_by_server(files)
    if changed is not None:
        # When the server changed is not known, only when a read found it.
        return changed
    # Else it is held back for one of these three files, so it has been
    # since the newest of them was written. A file that cannot be looked at
    # says nothing of when.
    paths = (
        mapping_path(parts.own_dir, server),
        copy_path(parts.store_dir, server),
        switches_path(parts.store_dir, server),
    )
    times: list[float] = []
    for path in paths:
        try:
            times.append(path.stat().st_mtime)
        except OSError:
            continue
    # None looked at is a server whose files went since the list read them.
    return datetime.fromtimestamp(max(times), UTC) if times else now


def _holding_up(connector: Connector, held_up: tuple[HeldUp, ...]) -> AttentionEntry:
    server = connector.server
    # It has the id of the entry it takes the place of, but is since the
    # first of what waits: one you put off while nothing waited is back.
    line = (
        f"The sign-in of {_called(connector)} has ended, and work waits for a new one."
    )
    return AttentionEntry(
        id=f"sign_in_ending:{server}",
        kind="sign_in_ending",
        since=held_up[0].since,
        line=marked(line, "harness"),
        connector=server,
        account=_called(connector),
        holds_up=held_up,
    )


def _called(connector: Connector) -> str:
    if connector.name == connector.title:
        return connector.title
    return f"{connector.title}: {connector.name}"


def _ending(connector: Connector, end: datetime, now: datetime) -> AttentionEntry:
    server = connector.server
    said = "has ended" if end <= now else f"ends at {utc_text(end)}"
    line = f"The sign-in of {_called(connector)} {said}. Sign in again at the Mac."
    return AttentionEntry(
        id=f"sign_in_ending:{server}",
        kind="sign_in_ending",
        since=utc_text(end - ENDING_AHEAD),
        line=marked(line, "harness"),
        due=utc_text(end),
        connector=server,
        account=_called(connector),
    )


ATTENTION: tuple[AttentionSource, ...] = (connectors_held_back, sign_ins_needed)
