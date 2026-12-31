"""What a change would carry from one of your accounts into an organization's. Pure.

An organization can read what is in its account. So a phone number that was
read in your own mail is named to you before it goes in there.
"""

from collections.abc import Iterator, Sequence

from lamplighter.core.accounts import is_connector_name, server_of
from lamplighter.core.attached_sheet import AttachedSheet
from lamplighter.core.connector_grant import accounts_in
from lamplighter.core.event_types import TOOL_INTENT, TOOL_RESULT
from lamplighter.core.private_detail import unshared_details
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import OpenCall, RunView
from lamplighter.core.shared_words import shown_words, words_of
from lamplighter.ports import Event, JsonValue, ToolEntry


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
    may have put it there, after reading an account that this one never did.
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
    others = [(server, text) for server, text in read if server != into.id]
    sent = "\n".join(texts_in(call.call.arguments or {}))
    if attached is not None:
        sent = f"{sent}\n{attached.words}"
    shared = [*words_of(events, view, spec).shared, *known]
    found: list[str] = []
    for detail in unshared_details(sent, shared, [text for _, text in others]):
        server = next((server for server, text in others if detail.is_in(text)), None)
        if server is None:
            continue
        account = accounts.get(server)
        called = server if account is None else account.called
        found.append(f"{detail.in_words()} from {called}")
    return f"It has {' and '.join(found)}" if found else None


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
    # Each account's id, with a text one of its tools gave.
    intents: dict[str | None, str] = {}
    for event in events:
        if event.type == TOOL_INTENT:
            intents[event.event_id] = str(event.payload.get("name"))
        elif event.type == TOOL_RESULT:
            name = intents.get(event.cause, "")
            if is_connector_name(name):
                yield server_of(name), shown_words(event.payload)
