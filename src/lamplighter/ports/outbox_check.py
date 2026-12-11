"""Checks the input of an outbox call, so every outbox refuses the same things."""

from lamplighter.ports.event_check import invalid
from lamplighter.ports.failure import Failure
from lamplighter.ports.json_text import saved_size
from lamplighter.ports.outbound import ApprovalAsk, DeliveryReceipt, Outbound, Stamp
from lamplighter.ports.owner_records import PLACE_VALUES
from lamplighter.ports.value_rules import (
    is_channel,
    is_hash,
    is_id,
    is_native_text,
    is_time_text,
)


def check_enqueue(out: Outbound, max_record_bytes: int, source: str) -> Failure | None:
    """Give the Failure for a message no outbox may take, or None."""
    problem = _outbound_problem(out)
    if problem is not None:
        return invalid(problem, source)
    try:
        size = saved_size(out)
    except ValueError:
        return invalid("The message cannot be saved as JSON.", source)
    if size > max_record_bytes:
        return Failure(
            kind="too_large",
            effect="none",
            message=f"The message is over {max_record_bytes} bytes.",
            source=source,
        )
    return None


def check_receipt(receipt: DeliveryReceipt, source: str) -> Failure | None:
    """Give the Failure for a receipt no outbox may save, or None."""
    if not is_time_text(receipt.at):
        return invalid("A receipt's time must be in the saved form.", source)
    if receipt.channel is not None and not is_channel(receipt.channel):
        return invalid("A receipt's channel breaks the channel rule.", source)
    if receipt.native_ids and receipt.channel is None:
        return invalid("A receipt with native ids names their channel.", source)
    if not all(is_native_text(native_id) for native_id in receipt.native_ids):
        return invalid("Each native id must be 1 to 256 long.", source)
    if len(set(receipt.native_ids)) != len(receipt.native_ids):
        return invalid("A receipt holds each native id once.", source)
    return None


# The longest reason a row is given up for. It is the sender's own words.
LONGEST_GIVE_UP_REASON = 500


def check_give_up(reason: str, source: str) -> Failure | None:
    """Give the Failure for a reason no outbox may save, or None."""
    if not 1 <= len(reason) <= LONGEST_GIVE_UP_REASON:
        return invalid(
            f"A reason to give up must be 1 to {LONGEST_GIVE_UP_REASON} long.", source
        )
    return None


def unknown_outbound(out_id: str, source: str) -> Failure:
    """Build the failure for an out_id the outbox never saw."""
    return invalid(f"No outbox row has the id {out_id}.", source)


def _outbound_problem(out: Outbound) -> str | None:
    if not is_hash(out.out_id):
        return "out_id must be a SHA-256 in hex."
    if not is_id(out.session_id):
        return "The session id breaks the id rule."
    if out.kind not in ("reply", "notice", "approval_request"):
        return "kind must be reply, notice or approval_request."
    if (out.kind == "approval_request") != (out.approval is not None):
        return "An approval request, and only one, carries its approval."
    if out.stamp is not None and out.kind != "reply":
        return "Only a reply carries a stamp."
    if out.place is not None and out.place not in PLACE_VALUES:
        return "place must be mac, phone or None."
    problem = _approval_problem(out.approval) or _stamp_problem(out.stamp)
    if problem is not None:
        return problem
    if out.maybe_duplicate:
        # Only `due` sets it, from what the outbox has saved about the row.
        return "A message being enqueued cannot already be a possible repeat."
    if out.v < 1:
        return "v must be 1 or more."
    return None


def _approval_problem(approval: ApprovalAsk | None) -> str | None:
    if approval is None:
        return None
    if not is_id(approval.approval_id):
        return "The approval id breaks the id rule."
    if not approval.summary:
        return "An approval request has a summary."
    if not is_time_text(approval.expires_at):
        return "An approval's expiry must be a time in the saved form."
    return None


def _stamp_problem(stamp: Stamp | None) -> str | None:
    if stamp is None:
        return None
    if not (is_time_text(stamp.sent_at) and is_time_text(stamp.seen_at)):
        return "A stamp's times must be in the saved form."
    return None
