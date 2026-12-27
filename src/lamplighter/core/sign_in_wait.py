"""A run that waits until you have signed in again to an account its calls need."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from lamplighter.core.account_picks import pick_of
from lamplighter.core.event_types import (
    ACCOUNT_PICKED,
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

# After any of these the model is asked, whatever its last results said.
ENDS_THE_NEED = (MODEL_REQUEST, USER_MESSAGE, SIGNED_IN_AGAIN)


@dataclass(frozen=True, slots=True)
class SignInNeed:
    """The accounts the newest results of a run asked you to sign in to.

    `accounts` holds each server's name with the time its newest call was
    refused, so a sign-in made before that is not taken for a new one.
    `awaited` names the servers of the run's wait as last saved, and none
    before it is.
    """

    accounts: tuple[tuple[str, str], ...]
    awaited: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AwaitingSignIn:
    """A run that waits for you to sign in again, before it asks its model.

    `session_id` is the run's own session, since a sub-run's child is given
    no account's tools. `accounts` holds each server it waits for with the
    time its newest call was refused. `until` is when the wait lapses, for a
    job's run, and None for a run that waits until you sign in or send a
    message. `portable_config_id` is the stored config the run is on, so the
    worker can wake the run when that config is taken out of use.
    """

    session_id: str
    accounts: tuple[tuple[str, str], ...]
    until: str | None
    portable_config_id: str | None

    @property
    def servers(self) -> tuple[str, ...]:
        """Give the accounts' servers alone."""
        return tuple(server for server, _ in self.accounts)


async def never_awaited(server: str, since: str) -> SignInState:
    """Say there is no account to wait for, for a caller that waits for no sign-in."""
    del server, since
    return "gone"


def sign_in_need(run: Sequence[Event]) -> SignInNeed | None:
    """Give the sign-ins the open run needs before its next model call, if any.

    Only the results no model has read yet count. Your message, and the note
    that you signed in, each end the need: the model is asked after them. A look
    made in several accounts at once needs none while another of them answered:
    the model says which one it could not look in.
    """
    answered = _looks_answered(run)
    accounts: dict[str, str] = {}
    awaited: tuple[str, ...] = ()
    for event in reversed(run):
        if event.type in ENDS_THE_NEED:
            break
        if event.type == SIGN_IN_AWAITED and not awaited:
            awaited = servers_of(event)
        server = event.payload.get("sign_in_to")
        waits = event.payload.get("call_id") not in answered
        if event.type == TOOL_RESULT and isinstance(server, str) and waits:
            accounts.setdefault(server, event.at)
    if not accounts:
        return None
    return SignInNeed(tuple(sorted(accounts.items())), awaited)


def _looks_answered(run: Sequence[Event]) -> frozenset[str]:
    """Give the calls of each look in several accounts that one of them answered."""
    looks: dict[str, set[str]] = {}
    worked: set[str] = set()
    for event in reversed(run):
        if event.type in ENDS_THE_NEED:
            break
        if event.type == ACCOUNT_PICKED:
            pick = pick_of(event)
            if pick.rule in ("every", "named"):
                looks.setdefault(pick.asked_as, set()).add(pick.call_id)
        elif event.type == TOOL_RESULT and event.payload.get("is_error") is False:
            worked.add(str(event.payload.get("call_id")))
    return frozenset(
        call for calls in looks.values() if calls & worked for call in calls
    )


def servers_of(event: Event) -> tuple[str, ...]:
    """Give the servers a saved `sign_in_awaited` names."""
    servers = event.payload.get("servers")
    if not isinstance(servers, list):
        raise ValueError("a sign_in_awaited holds its servers")
    return tuple(str(server) for server in servers)


def signed_in_note(event: Event) -> str:
    """Give the note a saved `signed_in_again` holds, as the model reads it.

    It is saved with the event, so a later change of its words never
    changes a request the session already made.
    """
    note = event.payload.get("note")
    if not isinstance(note, str):
        raise ValueError("a signed_in_again holds its note")
    return note
