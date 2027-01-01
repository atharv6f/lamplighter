"""The `connectors review` command: a server's file and live tools shown, then your yes.

A yes writes the approved copy, the only thing that lets the server's
tools reach the model. So everything the copy holds is shown first: the
file's `[server]` tables, with each line that changed since the copy you
approved before marked, and every row with what the server says of its
tool. Every text from the file or the server is escaped, so none can move
the cursor, hide a line or look like the question.
"""

import asyncio
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, cast

from lamplighter.adapters.mcp import LiveTools, ServerLink
from lamplighter.adapters.mcp_wire import MODERN, SessionFailure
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
)
from lamplighter.app.connector_save import rows_new_since, save_approval
from lamplighter.core import CLASS_WORDS, escaped
from lamplighter.ports import (
    Clock,
    ConfirmRule,
    ConnectorRow,
    ConnectorServer,
    CredentialBroker,
    Failure,
    JsonObject,
    Secret,
    ServerTransport,
    SignIn,
    UndoRule,
    saved_json,
    utc_text,
)

# `link_for(server, transport, sign_in, hashes, confirm)` gives a link to a
# server held to `hashes`, which a listing that compares nothing leaves
# empty. `confirm` is the rule of its file for answering its question.
type LinkFor = Callable[
    [str, ServerTransport, SignIn, Mapping[str, str], ConfirmRule | None], ServerLink
]

YES = "yes"
NOTHING = "Nothing was approved."
_CHANGED = "* "
_SAME = "  "


@dataclass(frozen=True, slots=True)
class ReviewParts:
    """What a review needs. `app/main.py` builds these.

    `link_for` gives a link to the server a file names, for a listing of
    its tools. `ask` reads your answer, and `say` prints one line.
    """

    own_dir: str
    store_dir: str
    limits: FileLimits
    broker: CredentialBroker
    link_for: LinkFor
    clock: Clock
    ask: Callable[[], str]
    say: Callable[[str], None]


async def review_command(server: str, parts: ReviewParts) -> int:
    """Show a server's file and live tools, and write its approved copy at your yes."""
    # Every later step uses these bytes, so an edit made during the review
    # is not covered by your yes, and its hash will not match at the start.
    text = mapping_bytes(parts.own_dir, server)
    if isinstance(text, str):
        parts.say(f"{text} {NOTHING}")
        return 1
    checked = await _checked(server, text, parts)
    if isinstance(checked, str):
        parts.say(f"{checked} {NOTHING}")
        return 1
    mapping, record, live, definitions = checked
    old = _old_copy(parts.store_dir, server)
    new_rows = rows_new_since(old, mapping, parts.limits)
    for line in review_lines(mapping, record, text, old, live, definitions):
        parts.say(line)
    if new_rows:
        parts.say("")
        parts.say(new_rows_line(new_rows))
    parts.say(f"Type yes to approve {server}, or anything else to leave it.")
    if parts.ask().strip() != YES:
        parts.say(NOTHING)
        return 1
    approved_at = utc_text(parts.clock.now())
    unsaved = save_approval(
        parts.store_dir, server, text, live.revision, definitions, approved_at, new_rows
    )
    if unsaved is not None:
        parts.say(f"{unsaved}. {NOTHING}")
        return 1
    parts.say(f"{server} is approved. The service uses it after its next start.")
    return 0


def new_rows_line(new_rows: frozenset[str]) -> str:
    """Give the line that names the rows an approval saves off."""
    return (
        "New since the copy you approved, so saved off until you switch it on"
        f" in the Mac app: {', '.join(sorted(new_rows))}."
    )


type Checked = tuple[MappingFile, ConnectorServer, LiveTools, dict[str, JsonObject]]


async def _checked(server: str, text: bytes, parts: ReviewParts) -> Checked | str:
    mapping = read_mapping(server, text, parts.limits)
    if isinstance(mapping, str):
        return mapping
    live = await _live(mapping, parts)
    if isinstance(live, str):
        return live
    definitions = used_definitions(mapping, live.tools)
    if isinstance(definitions, str):
        return definitions
    # The fourth check, against the live tools in place of a copy.
    record = approved(mapping, definitions)
    if isinstance(record, str):
        return record
    return mapping, record, live, definitions


async def _live(mapping: MappingFile, parts: ReviewParts) -> LiveTools | str:
    live = await live_tools(mapping, parts.broker, parts.link_for)
    return live.line if isinstance(live, NotListed) else live


@dataclass(frozen=True, slots=True)
class NotListed:
    """Why a server's live tools were not listed: its line, and whether a sign-in would.

    `sign_in_needed` is true when the server asked for a sign-in, or the
    sign-in it had was refused and could not be renewed.
    """

    line: str
    sign_in_needed: bool


async def live_tools(
    mapping: MappingFile, broker: CredentialBroker, link_for: LinkFor
) -> LiveTools | NotListed:
    """List a server's live tools with its sign-in, renewed once if refused.

    A server whose `tools/list` needs no token is listed before its first
    sign-in, so only a token that is there but unreadable stops it first.
    """
    server = mapping.server
    token: Secret | None = None
    if mapping.sign_in.kind != "none":
        got = await broker.token(server)
        if isinstance(got, Failure) and got.kind != "needs_user":
            line = f"The sign-in of {server} could not be read: {escaped(got.message)}"
            return NotListed(line, sign_in_needed=False)
        token = got if isinstance(got, Secret) else None
    link = link_for(
        mapping.server, mapping.transport, mapping.sign_in, {}, mapping.confirm
    )
    live = await listed_tools(link, mapping, token)
    if (
        isinstance(live, SessionFailure)
        and live.kind == "sign_in_needed"
        and token is not None
    ):
        # As the provider does: a refused token is renewed once, so a token
        # that only ran out does not ask you for a new sign-in.
        renewed = await broker.renew(server, token)
        if isinstance(renewed, Secret):
            live = await listed_tools(link, mapping, renewed)
        elif renewed.kind != "needs_user":
            line = (
                f"The sign-in of {server} could not be renewed:"
                f" {escaped(renewed.message)}"
            )
            return NotListed(line, sign_in_needed=False)
    if isinstance(live, SessionFailure):
        return NotListed(
            _not_listed(server, live, token is not None),
            sign_in_needed=live.kind == "sign_in_needed",
        )
    if isinstance(live, str):
        return NotListed(live, sign_in_needed=False)
    return live


async def listed_tools(
    link: ServerLink, mapping: MappingFile, token: Secret | None
) -> LiveTools | SessionFailure | str:
    """List the live tools within the server's time, or say why they are not listed.

    A start the launcher refused, or a server not reached, is said in its
    escaped line, with the server's name.
    """
    server, seconds = mapping.server, mapping.timeout_seconds
    try:
        async with asyncio.timeout(seconds):
            live = await link.list_live(token, seconds)
    except TimeoutError:
        return f"{server} did not list its tools in time ({seconds} s)."
    if isinstance(live, Failure):
        return f"{server} could not be reached: {escaped(live.message)}"
    return live


def _not_listed(server: str, failure: SessionFailure, had_token: bool) -> str:
    if failure.kind == "sign_in_needed":
        again = " again" if had_token else ""
        return (
            f"{server} lists its tools only after a sign-in. Sign in{again} first:"
            f" lamplighter connectors sign-in {server}."
        )
    return f"{server} could not list its tools: {escaped(failure.message)}"


def used_definitions(
    mapping: MappingFile, tools: list[dict[str, Any]]
) -> dict[str, JsonObject] | str:
    """Give each tool a row, an undo or a name uses, as the server sent it."""
    used = {row.server_tool for row in mapping.rows}
    used |= {row.undo.tool for row in mapping.rows if row.undo is not None}
    used |= {row.named_by for row in mapping.rows if row.named_by is not None}
    found: dict[str, JsonObject] = {}
    for tool in tools:
        name = tool.get("name")
        if not isinstance(name, str) or name not in used:
            continue
        if name in found:
            # A call could reach either definition, so neither is the one
            # you would approve.
            return f"{mapping.server} lists its tool {escaped(name)} more than once."
        found[name] = cast(JsonObject, tool)
    return found


def _old_copy(store_dir: str, server: str) -> ApprovedCopy | None | str:
    """Give the copy you approved before, None if there is none, or why it is unread."""
    path = copy_path(store_dir, server)
    if not path.is_file():
        return None
    copy = read_copy(server, path.read_bytes())
    return (
        copy
        if copy is not None
        else "The copy you approved before cannot be read, so every line is new."
    )


def review_lines(
    mapping: MappingFile,
    record: ConnectorServer,
    text: bytes,
    before: ApprovedCopy | None | str,
    live: LiveTools,
    definitions: Mapping[str, JsonObject],
) -> list[str]:
    """Give the lines a review shows before it asks.

    `before` is the copy you approved before, None when there is none, or
    why it could not be read.
    """
    lines = [f"Review of {record.name}, from connectors/{record.name}.toml."]
    if before is None:
        lines.append("There is no copy you approved before, so every line is new.")
    elif isinstance(before, str):
        lines.append(before)
    else:
        lines.append("A line marked * is new or changed since the copy you approved.")
    old = before if isinstance(before, ApprovedCopy) else None
    lines += ["", "The server, as your file names it:"]
    lines += server_table_lines(text, old)
    mark = _SAME if old is not None and old.revision == live.revision else _CHANGED
    lines.append(f"{mark}It speaks MCP {escaped(live.revision)}.")
    lines += _confirm_lines(record, live.revision)
    mapped = {row.model_name: row for row in mapping.rows}
    for row in record.rows:
        lines += ["", *row_lines(row, mapped[row.model_name], definitions)]
    return lines


def _confirm_lines(record: ConnectorServer, revision: str) -> list[str]:
    """Give what your file's `[server.confirm]` lets the server ask, if it has one."""
    confirm = record.confirm
    if confirm is None:
        return []
    lines = [
        f"  {record.name} may ask you to confirm a call. Lamplighter puts its"
        f" question to you, and your yes answers {confirm.yes} to {confirm.field}."
        " A no sends nothing."
    ]
    if revision != MODERN:
        # An older server asks by a request of its own while the call is
        # open, which this client does not serve: it answers only the newer
        # revision's way, a result that names the input it wants.
        lines.append(
            f"  ! It speaks an older MCP than {MODERN}, where it cannot ask this"
            " way, so the table does nothing."
        )
    return lines


def server_table_lines(text: bytes, old: ApprovedCopy | None) -> list[str]:
    """Give each value of the file's `[server]` tables, marked when it changed."""
    now = _server_values(text.decode("utf-8"))
    before = _server_values(old.file_text) if old is not None else {}
    lines = [
        f"{_SAME if before.get(key) == value else _CHANGED}{key} = {value}"
        for key, value in now.items()
    ]
    lines += [f"{_CHANGED}{key} is gone." for key in before if key not in now]
    return lines


def _server_values(text: str) -> dict[str, str]:
    """Give each value under `[server]` by its dotted key, escaped, in file order."""
    try:
        table = tomllib.loads(text).get("server", {})
    except tomllib.TOMLDecodeError:
        # Only an old copy can hold such a text: this file passed its
        # checks. Its lines are then all shown as new.
        return {}
    values: dict[str, str] = {}
    _flatten("server", table, values)
    return values


def _flatten(key: str, value: object, into: dict[str, str]) -> None:
    if isinstance(value, dict):
        for inner, held in cast(dict[str, object], value).items():
            _flatten(f"{key}.{escaped(inner)}", held, into)
        return
    into[key] = escaped(saved_json(cast(Any, value)))


def row_lines(
    row: ConnectorRow, mapped: MappedRow, definitions: Mapping[str, JsonObject]
) -> list[str]:
    """Give the lines of one row: what the model sees, and what the server says."""
    tool = definitions[row.server_tool]
    seen = "seen by others" if row.seen_by_others else "not seen by others"
    lines = [
        f"{row.model_name}, in the set {row.set_name}:"
        f" {CLASS_WORDS[row.action_class]}, {seen}.",
        f"  Server tool: {escaped(row.server_tool)}.",
    ]
    title = tool.get("title")
    if isinstance(title, str):
        lines.append(f"  Its title: {escaped(title)}")
    lines.append(f"  What the model reads of it: {escaped(row.description)}")
    hints = tool.get("annotations")
    lines.append(f"  Its hints: {_json_line(hints) if hints else 'none stated.'}")
    if row.action_class == "read" and not _says_read_only(hints):
        lines.append("  ! Your file calls it a read, and the server does not say so.")
    lines.append(f"  Its arguments: {_json_line(row.arguments_schema)}")
    if row.fixed:
        lines.append(f"  Fixed by your file: {_json_line(row.fixed)}")
    if mapped.drop:
        lines.append(f"  Dropped by your file: {escaped(', '.join(mapped.drop))}.")
    if row.sheet_into is not None:
        lines.append(
            "  The model names a sheet. The app makes its Excel file and sends that as"
            f" {escaped(row.sheet_into)}."
        )
    lines += _bound_lines(row, mapped)
    lines += _undo_lines(row, definitions)
    if row.named_by is not None:
        lines.append(f"  Its {row.target[0]} is named by: {escaped(row.named_by)}.")
    if row.sends is not None:
        lines.append(
            "  A job may send with it by itself, to a place you agree to with the job:"
            f" {escaped(row.sends.to)} names the place, and"
            f" {escaped(', '.join(row.sends.texts))} is what it says there."
        )
        if row.sends.look_up is not None:
            lines.append(f"  {escaped(row.sends.look_up.tool)} looks the place up.")
    return lines


def _bound_lines(row: ConnectorRow, mapped: MappedRow) -> list[str]:
    # The bound that holds is the lower of the file's and the server's.
    properties = cast(dict[str, Any], row.arguments_schema["properties"])
    lines: list[str] = []
    for name, most in sorted(mapped.most_items.items()):
        held = cast(int, properties[name]["maxItems"])
        if held == most:
            said = (
                f"  Bounded by your file: {escaped(name)} holds at most {most:,} items."
            )
        else:
            said = (
                f"  Bounded: {escaped(name)} holds at most {held:,} items, the"
                f" server's own bound, which is below your file's {most:,}."
            )
        lines.append(said)
    return lines


def _undo_lines(row: ConnectorRow, definitions: Mapping[str, JsonObject]) -> list[str]:
    if row.undo is None:
        return []
    undo = row.undo
    given: dict[str, str] = {name: "fixed" for name in undo.fixed}
    given |= {
        name: f"from the call's {key}" for name, key in undo.from_arguments.items()
    }
    given |= {name: f"from its result at {at}" for name, at in undo.from_result.items()}
    given |= {
        name: f"from each item of its result at {at}, at {inner}"
        for name, (at, inner) in undo.from_result_items.items()
    }
    parts = ", ".join(f"{name} {how}" for name, how in sorted(given.items()))
    lines = [f"  Undone by: {escaped(undo.tool)}, with {escaped(parts) or 'nothing'}."]
    lines += _gathered_bound_lines(undo, definitions[undo.tool])
    if undo.fixed:
        lines.append(f"  The undo's fixed values: {_json_line(undo.fixed)}")
    if undo.note is not None:
        lines.append(f"  Your note on it: {escaped(undo.note)}")
    return lines


def _gathered_bound_lines(undo: UndoRule, tool: JsonObject) -> list[str]:
    # A list the undo takes may be shorter than what the call can make, so
    # its bound is shown beside the call's own.
    schema = tool.get("inputSchema")
    found = (
        cast(dict[str, Any], schema).get("properties")
        if isinstance(schema, dict)
        else None
    )
    properties = cast(dict[str, Any], found) if isinstance(found, dict) else {}
    lines: list[str] = []
    for name in sorted(undo.from_result_items):
        inner = properties.get(name)
        most = (
            cast(dict[str, Any], inner).get("maxItems")
            if isinstance(inner, dict)
            else None
        )
        if type(most) is int:
            lines.append(f"  The undo's {escaped(name)} takes at most {most:,} items.")
    return lines


def _says_read_only(hints: object) -> bool:
    return (
        isinstance(hints, dict)
        and cast(dict[str, object], hints).get("readOnlyHint") is True
    )


def _json_line(value: object) -> str:
    return escaped(saved_json(cast(Any, value)))
