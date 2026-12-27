"""Builds the ledger's record of one change from the call that asks for it."""

import hashlib
from collections.abc import Sequence

from lamplighter.core.run_view import OpenCall
from lamplighter.ports import (
    Action,
    ActionClass,
    JsonObject,
    canonical_json,
    effect_key,
    saved_json,
)


def action_for(
    session_id: str,
    call: OpenCall,
    action_class: ActionClass,
    target: str,
    outward: bool,
    seen_by_others: bool,
) -> Action:
    """Give the action of a call, from where it came from and what it changes.

    Every field is worked out from the saved reply, the class, the target
    and the two flags that say who sees what the call sends, so a pass
    after a kill builds the same action and `begin` finds the row it saved.
    Raises ValueError for a call whose arguments did not parse, because
    such a call is never planned.
    """
    arguments = call.call.arguments
    if arguments is None:
        raise ValueError("a call whose arguments did not parse has no action")
    return Action(
        session_id=session_id,
        reply_seq=call.reply_seq,
        call_index=call.place,
        attempt=0,
        tool=call.call.name,
        args=arguments,
        action_class=action_class,
        target=target,
        effect_key=effect_key(session_id, call.reply_seq, call.place, 0),
        action_hash=action_hash(call.call.name, arguments, target),
        outward=outward,
        seen_by_others=seen_by_others,
    )


def action_hash(tool: str, arguments: JsonObject, target: str) -> str:
    """Give the hash that an approval of this action will be bound to.

    The arguments go in as their saved text, so a float in them is hashed
    as it was saved.
    """
    text = canonical_json(["action", tool, saved_json(arguments), target])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def question_bound_hash(action_hash: str, question_hash: str) -> str:
    """Give the hash a yes is bound to for a call whose server asked a question.

    So a yes to one question of the server never answers another.
    """
    text = canonical_json(["question_bound", action_hash, question_hash])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def card_hash(action_hashes: Sequence[str]) -> str:
    """Give the hash a yes is bound to for several actions, in their order."""
    text = canonical_json(["card", *action_hashes])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def save_bound_hash(action_hash: str, commit: str | None) -> str:
    """Give the hash a yes is bound to for a call on a saved copy: the action
    and the save's commit.

    So a yes to a push of one save never pushes another. A save with no
    commit binds the yes to that too.
    """
    text = canonical_json(["saved", action_hash, commit])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
