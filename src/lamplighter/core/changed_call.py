"""What you may change in a call before you say yes to it, and the call you made of it.

The model's call stays in its reply as the model wrote it. What you changed is
saved with your yes, so both versions are kept. Your yes is bound to a hash of
what the question showed and of your changes together, so it can only be a yes
to the version you wrote.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, replace

from lamplighter.core import harness_texts
from lamplighter.core.account_picks import SavedPick
from lamplighter.core.accounts import full_name, tool_of
from lamplighter.core.arguments_check import problems
from lamplighter.core.attached_sheet import takes_the_file
from lamplighter.core.connector_grant import accounts_in, has_tool
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import (
    ChangedCall,
    JsonObject,
    JsonValue,
    ToolCallPart,
    ToolEntry,
    canonical_json,
    from_stored,
    saved_json,
    to_plain,
)
from lamplighter.ports.owner_records import ArgumentForm

# The field of a result that says what you changed in its call.
CHANGED_BY_YOU = "changed_by_you"


@dataclass(frozen=True, slots=True)
class OtherAccount:
    """An account the call could go to in place of the one it was given."""

    id: str
    app: str
    name: str
    address: str | None


@dataclass(frozen=True, slots=True)
class MayChange:
    """What a new version of a call is held against, as its question saved it.

    `schema` is the tool's own, and `accounts` the others it could go to.
    """

    schema: JsonObject
    accounts: tuple[OtherAccount, ...] = ()


def may_change(
    pick: SavedPick | None, entry: ToolEntry, spec: RunSpec
) -> JsonObject | None:
    """Give what a question saves of how its call may be changed, or None if it may not.

    A read is left as it is, and so is what has a form of its own to change it
    in: a job, a skill, and a saved change to push. A press on a page is about
    the one part of it that was looked at. A change on one of Lamplighter's own
    pages takes the yes of just that change, and another one may take more.
    """
    fixed = entry.standing or entry.checked_first or entry.saves_first
    if fixed or entry.own_pages or entry.action_class == "read":
        return None
    accounts = () if pick is None else _other_accounts(pick, entry, spec)
    return {"schema": takes_the_file(entry), "accounts": to_plain(accounts)}


def read_may_change(saved: JsonValue) -> MayChange | None:
    """Read what `may_change` saved, or None for a call that may not be changed."""
    return None if saved is None else from_stored(MayChange, saved)


def changed_note(payload: JsonObject) -> str | None:
    """Give what the model is told of what you changed in a call, from its result."""
    changed = payload.get(CHANGED_BY_YOU)
    if changed is None:
        return None
    return harness_texts.changed_by_you(json.dumps(changed, ensure_ascii=False))


def form_of(value: JsonValue) -> ArgumentForm | None:
    """Say how a new value for an argument that holds this one is written.

    None for a table, which has no plain form to write, so it stays as the
    model gave it.
    """
    match value:
        case bool():
            return "yes_no"
        case str():
            return "text"
        case int() | float():
            return "number"
        case list() if all(isinstance(each, str) for each in value):
            return "lines"
        case _:
            return None


def changed_hash(shown: str, changes: Sequence[ChangedCall]) -> str:
    """Give the hash a yes to your version is bound to. With no change it is `shown`."""
    if not changes:
        return shown
    ordered = sorted(changes, key=lambda each: each.call_index)
    mine: list[JsonValue] = [
        [each.call_index, saved_json(each.arguments), each.account, each.left_out]
        for each in ordered
    ]
    text = canonical_json(["changed_by_you", shown, mine])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def your_version(
    part: ToolCallPart, may: MayChange | None, change: ChangedCall
) -> ToolCallPart | str:
    """Give the call with your changes in it, or say why they do not fit it."""
    if may is None:
        return "this call cannot be changed"
    before = part.arguments or {}
    for name, value in change.arguments.items():
        form = form_of(before.get(name))
        if form is None or form_of(value) != form:
            return f"{name} cannot be changed to that"
    arguments = {**before, **change.arguments}
    wrong = problems(may.schema, arguments)
    if wrong:
        return "; ".join(wrong)
    name = part.name
    if change.account is not None:
        if all(each.id != change.account for each in may.accounts):
            return "it cannot go to that account"
        name = full_name(change.account, tool_of(name))
    return replace(part, name=name, arguments=arguments)


def _other_accounts(
    pick: SavedPick, entry: ToolEntry, spec: RunSpec
) -> tuple[OtherAccount, ...]:
    # What is about a thing one account holds, such as an answer to a mail,
    # makes no sense in another.
    if pick.account is None or pick.rule == "there":
        return ()
    # Nothing on the card shows what is in an attached sheet, and it was not held
    # against an organization's account. Asked for in the chat, it would be.
    unread = entry.sheet_into is not None
    tool = tool_of(entry.spec.name)
    return tuple(
        OtherAccount(each.id, each.title, each.name, each.address)
        for each in accounts_in(spec.connector_sets)
        if each.service == pick.service
        and each.id != pick.account
        and not (unread and each.company)
        and has_tool(spec.connector_sets, each, tool)
    )
