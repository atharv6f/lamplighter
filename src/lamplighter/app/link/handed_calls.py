"""A call of an app's tool that a press in the app hands over, as its inbox row."""

from collections.abc import Callable
from dataclasses import dataclass

from lamplighter.app.link.mac_rows import MAC_SENDER
from lamplighter.core import GrantedSet
from lamplighter.core.accounts import full_name
from lamplighter.ports import HANDED_CHANNEL, HandedCall, Inbound, session_id_for
from lamplighter.ports.owner_link import Refusal, refusal

_NO_ACCOUNT = "No account that this can go to is connected."


@dataclass(frozen=True)
class HandedCallParts:
    """What a press that hands a call over needs.

    `given` gives the tools of your accounts as the next run has them, with those
    that no model is told of. `max_record_bytes` is the inbox's bound on one row.
    """

    given: Callable[[], tuple[GrantedSet, ...]]
    max_record_bytes: int


def handed_row(
    call: HandedCall,
    *,
    request_id: str,
    text: str,
    now: str,
    outside: bool,
    kept_here: bool,
) -> Inbound:
    """Give the row that starts the call's own session, which asks you first.

    `text` says in a few words what was pressed. `outside` says that words in the
    call are not yours or this Mac's own, such as those of a page a model wrote.
    `kept_here` says that it is about something kept on this Mac.
    """
    return Inbound(
        channel=HANDED_CHANNEL,
        native_id=request_id,
        conversation=session_id_for(HANDED_CHANNEL, request_id),
        sender=MAC_SENDER,
        kind="message",
        text=text,
        sent_at=now,
        received_at=now,
        outside=outside,
        kept_here=kept_here,
        handed=call,
    )


def no_account_for(call: HandedCall, given: tuple[GrantedSet, ...]) -> Refusal | None:
    """Give the refusal for a call that no account you have could make, or None."""
    for each in given:
        account = each.whose
        if account.service != call.service or call.account not in (None, account.id):
            continue
        if full_name(account.id, call.tool) in each.tools:
            return None
    return refusal("no_account", _NO_ACCOUNT)
