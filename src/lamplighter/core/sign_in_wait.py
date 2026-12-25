"""A run that waits until you have signed in again to an account its calls need."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from lamplighter.core.event_types import (
    MODEL_REQUEST,
    SIGN_IN_AWAITED,
    SIGNED_IN_AGAIN,
    TOOL_RESULT,
    USER_MESSAGE,
)
from lamplighter.ports import Event

# What became of a sign-in a run needs: still needed, made since, or gone, as
# when you removed the account.
type SignInState = Literal["needed", "made", "gone"]


@dataclass(frozen=True, slots=True)
class SignInNeed:
    """The accounts the newest results of a run asked you to sign in to.

    `accounts` holds each server's name with the time its newest call was
    refused, so a sign-in made before that is not taken for a new one.
    `awaited` says the run's wait for them is saved.
    """

    accounts: tuple[tuple[str, str], ...]
    awaited: bool


@dataclass(frozen=True, slots=True)
class AwaitingSignIn:
    """A run that waits for you to sign in again, before it asks its model.

    `session_id` is the run's own session, since a sub-run's child is given
    no account's tools. `servers` are the accounts it waits for. `until` is when the
    wait lapses, for a job's run, and None for a run that waits until you
    sign in or send a message. `portable_config_id` is the stored config the
    run is on, so the worker can wake the run when that config is taken out
    of use.
    """

    session_id: str
    servers: tuple[str, ...]
    until: str | None
    portable_config_id: str | None


async def never_awaited(server: str, since: str) -> SignInState:
    """Say there is no account to wait for, for a caller that waits for no sign-in."""
    del server, since
    return "gone"


def sign_in_need(run: Sequence[Event]) -> SignInNeed | None:
    """Give the sign-ins the open run needs before its next model call, if any.

    Only the results no model has read yet count. Your message, and the note
    that you signed in, each end the need: the model is asked after them.
    """
    accounts: dict[str, str] = {}
    awaited = False
    for event in reversed(run):
        if event.type in (MODEL_REQUEST, USER_MESSAGE, SIGNED_IN_AGAIN):
            break
        if event.type == SIGN_IN_AWAITED:
            awaited = True
        server = event.payload.get("sign_in_to")
        if event.type == TOOL_RESULT and isinstance(server, str):
            accounts.setdefault(server, event.at)
    if not accounts:
        return None
    return SignInNeed(tuple(sorted(accounts.items())), awaited)


def signed_in_note(event: Event) -> str:
    """Give the note a saved `signed_in_again` holds, as the model reads it.

    It is saved with the event, so a later change of its words never
    changes a request the session already made.
    """
    note = event.payload.get("note")
    if not isinstance(note, str):
        raise ValueError("a signed_in_again holds its note")
    return note
