"""What you let this session read, though it is kept from its model otherwise. Pure.

You link a thing in a message, or start a chat about it. When it is kept on
this Mac and the session's model isn't, pressing Send is your yes to send it.
The yes is saved with the message, and it is for this session alone. It opens
the thing as it was when you pressed: what is added to it later stays here.
"""

from collections.abc import Mapping, Sequence

from lamplighter.core.session_links import links_of
from lamplighter.core.user_message import about_of
from lamplighter.ports import USER_MESSAGE, Event, JsonObject

# The tools that read one named thing, each with the argument that names it.
_READS: Mapping[str, tuple[str, str]] = {
    "read_chat": ("chat", "chat"),
    "look_at_jobs": ("job", "job"),
}
# What the harness puts in such a call. No schema offers it to the model.
SENT_OUT = "sent_out"


def sent_out_things(
    path: Sequence[Event],
) -> dict[tuple[str, str], JsonObject]:
    """Give each thing you let the session read, with its version and the time.

    `path` is the part of the session its model reads, so a yes in a message
    you changed since counts no more. A later yes takes an earlier one's place.
    """
    found: dict[tuple[str, str], JsonObject] = {}
    for event in path:
        if event.type != USER_MESSAGE:
            continue
        about = about_of(event.payload)
        named = [*links_of(event.payload), *(() if about is None else (about,))]
        for thing in named:
            if thing.sent_out is not None:
                # The time you pressed Send. The event is saved later: a message
                # may wait, and what is done meanwhile was not shown to you.
                at = event.payload["received_at"]
                yes: JsonObject = {"version": thing.sent_out, "at": at}
                found[(thing.kind, thing.id)] = yes
    return found


def yes_for_own_job(own: tuple[str, str] | None) -> dict[tuple[str, str], JsonObject]:
    """Give your yes to send out a job as its own run has it: by id and time."""
    # A job that was sent out is no longer kept, so no version of it is asked for.
    return {} if own is None else {("job", own[0]): {"version": "", "at": own[1]}}


def with_your_yes(
    tool: str,
    arguments: JsonObject,
    sent_out: Mapping[tuple[str, str], JsonObject],
) -> JsonObject:
    """Give a call's arguments with your yes for the thing it reads, if there is one."""
    # A yes the model wrote itself is never kept.
    own = {key: value for key, value in arguments.items() if key != SENT_OUT}
    if tool not in _READS:
        return arguments
    kind, key = _READS[tool]
    yes = sent_out.get((kind, str(arguments.get(key))))
    return own if yes is None else {**own, SENT_OUT: yes}


def version_of_yes(arguments: JsonObject) -> str | None:
    """Give the version of the thing your yes in a call is for, or None without one."""
    yes = arguments.get(SENT_OUT)
    version = yes.get("version") if isinstance(yes, dict) else None
    return version if isinstance(version, str) else None


def time_of_yes(arguments: JsonObject) -> str | None:
    """Give when you gave the yes in a call, or None without one."""
    yes = arguments.get(SENT_OUT)
    at = yes.get("at") if isinstance(yes, dict) else None
    return at if isinstance(at, str) else None
