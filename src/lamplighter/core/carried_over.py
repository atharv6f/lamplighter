"""What a change would carry from one of your accounts into an organization's. Pure.

An organization can read what is in its account. So a phone number that was
read in your own mail is named to you before it goes in there.
"""

from collections.abc import Iterator, Mapping, Sequence
from itertools import islice

from lamplighter.core.accounts import is_connector_name, server_of
from lamplighter.core.attached_sheet import AttachedSheet
from lamplighter.core.connector_grant import accounts_in
from lamplighter.core.event_types import TOOL_INTENT, TOOL_RESULT
from lamplighter.core.private_detail import PrivateDetail, carried_details
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import OpenCall, RunView
from lamplighter.core.shared_words import shown_words, words_of
from lamplighter.ports import Event, JsonObject, JsonValue, ToolEntry, read_output_id

# A sheet can hold hundreds, and a question that names them all could not be read.
_MOST_NAMED = 5
# Where a detail of an attached sheet came from when what its writer read is gone.
_DELETED = "a chat or job you deleted"


def carried_over(
    call: OpenCall,
    entry: ToolEntry,
    events: Sequence[Event],
    view: RunView,
    spec: RunSpec,
    attached: AttachedSheet | None = None,
) -> str | None:
    """Name each private detail the change takes from another account, or None.

    What you typed, what the web gave and what is in the account already
    count for nothing. What is in an attached sheet goes too, and another session
    may have put it there, after reading an account that this one never did. When
    such a session was deleted, nobody can tell what it read, so each detail of the
    sheet that nothing else explains is named.
    """
    name = call.call.name
    if entry.action_class == "read" or not is_connector_name(name):
        return None
    accounts = {each.id: each for each in accounts_in(spec.connector_sets)}
    into = accounts.get(server_of(name))
    if into is None or not into.company:
        return None
    read = list(_read_in_accounts(events))
    if attached is not None:
        read.extend(_read_in_accounts(attached.written_after))
    known = [text for server, text in read if server == into.id]
    called = {key: account.called for key, account in accounts.items()}
    others = [(called.get(key, key), text) for key, text in read if key != into.id]
    sent = "\n".join(texts_in(call.call.arguments or {}))
    if attached is not None:
        sent = f"{sent}\n{attached.words}"
        if attached.writer_deleted:
            others.append((_DELETED, attached.words))
    shared = [*words_of(events, view, spec).shared, *known]
    carried = carried_details(sent, shared, [text for _, text in others])
    found = [
        f"{detail.in_words()} from {_source(detail, others)}"
        for detail in islice(carried, _MOST_NAMED + 1)
    ]
    if not found:
        return None
    if len(found) > _MOST_NAMED:
        found[-1] = "more like these"
    return f"It has {' and '.join(found)}"


def _source(detail: PrivateDetail, others: Sequence[tuple[str, str]]) -> str:
    return next(called for called, text in others if detail.is_in(text))


def texts_in(value: JsonValue) -> Iterator[str]:
    """Give every text of a call's arguments, however deep it is."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for each in value.values():
            yield from texts_in(each)
    elif isinstance(value, list):
        for each in value:
            yield from texts_in(each)


def _read_in_accounts(events: Sequence[Event]) -> Iterator[tuple[str, str]]:
    # Each account's id, with a text one of its tools gave. A long one is cut, and
    # what `read_output` gives of the rest is the account's too.
    intents: dict[str | None, JsonObject] = {}
    cut: dict[JsonValue, str] = {}
    for event in events:
        if event.type == TOOL_INTENT:
            intents[event.event_id] = event.payload
        elif event.type == TOOL_RESULT:
            server = _account_read(intents.get(event.cause, {}), cut)
            if server is None:
                continue
            whole = event.payload.get("full_output")
            if isinstance(whole, dict):
                cut[whole.get("sha256")] = server
            yield server, shown_words(event.payload)


def _account_read(intent: JsonObject, cut: Mapping[JsonValue, str]) -> str | None:
    name = str(intent.get("name"))
    if is_connector_name(name):
        return server_of(name)
    more_of = read_output_id(str(intent.get("target")))
    if name != "read_output" or more_of is None:
        return None
    return cut.get(more_of[0])
