"""The accounts that were picked for the calls of a session, as its log saved them."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from lamplighter.core.accounts import Account
from lamplighter.core.event_types import ACCOUNT_PICKED, MODEL_RESPONSE
from lamplighter.core.pick_account import PickRule
from lamplighter.ports import Event, JsonObject, from_stored


@dataclass(frozen=True, slots=True)
class SavedPick:
    """One call's pick: the account's id, or None when the call was given back.

    `app` and `service` are the app's name for you and in the code. `name` and
    `address` are the account's as they were then, so a later change of either
    leaves what a model was told and you were asked as it was. For an account
    that isn't here, `name` is what the model called it. `several` says that
    the run had more than one account of the app, and `asked_as` is the id the
    model gave the call, which one look in several accounts shares.
    """

    call_id: str
    account: str | None
    service: str
    app: str
    name: str
    address: str | None
    rule: PickRule
    several: bool
    asked_as: str


def pick_of(event: Event) -> SavedPick:
    """Read a saved `account_picked`."""
    return from_stored(SavedPick, event.payload)


def picks_by_reply(events: Sequence[Event]) -> Mapping[int, Mapping[str, SavedPick]]:
    """Give the picks of each reply, by the reply's seq and then the call's id."""
    found: dict[int, dict[str, SavedPick]] = {}
    reply = 0
    for event in events:
        if event.type == MODEL_RESPONSE:
            reply = event.seq
        elif event.type == ACCOUNT_PICKED:
            pick = pick_of(event)
            found.setdefault(reply, {})[pick.call_id] = pick
    return found


def saved_pick(
    call_id: str,
    account: Account,
    rule: PickRule,
    *,
    several: bool,
    asked_as: str,
) -> JsonObject:
    """Give what is saved of a call that goes to this account."""
    return {
        "call_id": call_id,
        "account": account.id,
        "service": account.service,
        "app": account.title,
        "name": account.name,
        "address": account.address,
        "rule": rule,
        "several": several,
        "asked_as": asked_as,
    }


def given_back(
    call_id: str, one_of_app: Account, name: str, rule: PickRule, *, several: bool
) -> JsonObject:
    """Give what is saved of a call that no account got, about the one of this name."""
    saved = saved_pick(call_id, one_of_app, rule, several=several, asked_as=call_id)
    return {**saved, "account": None, "name": name, "address": None}
