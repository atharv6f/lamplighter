"""The port that keeps each message to you until a channel has shown it."""

from dataclasses import dataclass
from typing import Literal, Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.outbound import DeliveryReceipt, Outbound
from lamplighter.ports.owner_records import Place

type OutboxState = Literal["pending", "sending", "sent", "given_up"]


@dataclass(frozen=True, slots=True)
class OutboxRow:
    """Where one message to you stands, and whose it is.

    `reason` is set only for a row given up. Both times are the outbox's
    own, in the saved time form, and `sent_at` is None until it is sent.
    `place` is the place the row itself names (`Outbound.place`), None for
    a row that goes where its session's messages go.
    """

    out_id: str
    session_id: str
    state: OutboxState
    reason: str | None
    enqueued_at: str
    sent_at: str | None
    place: Place | None = None


@dataclass(frozen=True, slots=True)
class SentRow:
    """A row marked sent, and the channel its receipt names, or None for none."""

    row: OutboxRow
    channel: str | None


class Outbox(Protocol):
    """Every message to you, saved before it is sent and marked once it is.

    A row is "pending", "sending", "sent" or "given_up". Callers can rely
    on this:

    - `enqueue` returns only after the row is forced to the drive. A second
      `enqueue` with the same `out_id` and the same content writes nothing.
      The same `out_id` with other content is `conflict`.
    - `due` gives every row that is pending or sending, in the order they
      were enqueued. A row that is "sending", or that carries the mark below,
      comes back with `maybe_duplicate` set.
    - `start_send` moves a row to "sending" and is forced to the drive
      before it returns. The caller calls it before the send. If the row is
      already "sending", a send was cut off by a kill, so the row also gets
      a lasting mark that it may have gone out.
    - `mark_sent` moves a "pending" or "sending" row to "sent" and saves the
      receipt, with its native ids, in one transaction. A second call with
      the same receipt is a no-op.
    - `mark_failed` moves a row back to "pending" and saves the failure. If
      the failure's effect is not "none", the row gets the same lasting mark.
    - The mark is never taken off. Once a row may have gone out, every later
      copy says so.
    - `give_up` moves a "sending" row to "given_up" with its reason, for a
      message the channel says it will never take. "given_up" is an end
      state, like "sent". A second call with the same reason is a no-op.
    - `start_send`, `mark_sent` or `mark_failed` on a row in an end state
      is `conflict`, except the no-op above. So is `give_up` on a row that
      is not "sending" or is given up for another reason.
    - `session_of` gives the session of the row whose receipt holds that
      native id for that channel, or None. A native id in a second row's
      receipt is `conflict`, and nothing of that call is written.
    - `session_of_approval` gives the session of the approval request with
      that approval id, or None.
    - `rows_of` gives every row of a session, in every state, in the order
      they were enqueued.
    - `row` gives where one row stands, or None for an `out_id` never
      enqueued.
    - `sent_between` gives every row marked sent at or after `start` and
      before `end`, saved times both, in the order they were sent.
    - Any other call with an `out_id` the outbox never saw is
      `invalid_input`. An Outbound whose saved JSON is over the size limit
      is `too_large`.
    """

    async def enqueue(self, out: Outbound) -> None | Failure:
        """Save a message to send, or find the same one already saved."""
        ...

    async def due(self) -> tuple[Outbound, ...] | Failure:
        """Give every message still waiting to be sent, oldest first."""
        ...

    async def start_send(self, out_id: str) -> None | Failure:
        """Save that a send of this row is about to begin."""
        ...

    async def mark_sent(self, out_id: str, receipt: DeliveryReceipt) -> None | Failure:
        """Save that the row was sent, with the channel's receipt."""
        ...

    async def mark_failed(self, out_id: str, failure: Failure) -> None | Failure:
        """Save that a send failed, so the row is tried again later."""
        ...

    async def give_up(self, out_id: str, reason: str) -> None | Failure:
        """Save that the channel will never take this message, and why."""
        ...

    async def session_of(self, channel: str, native_id: str) -> str | None | Failure:
        """Give the session of the message the channel showed with this id."""
        ...

    async def session_of_approval(self, approval_id: str) -> str | None | Failure:
        """Give the session of the approval request with this id."""
        ...

    async def rows_of(self, session_id: str) -> tuple[OutboxRow, ...] | Failure:
        """Give where each message of the session stands, oldest first."""
        ...

    async def row(self, out_id: str) -> OutboxRow | None | Failure:
        """Give where one message stands, or None when it was never enqueued."""
        ...

    async def sent_between(self, start: str, end: str) -> tuple[SentRow, ...] | Failure:
        """Give each message sent from `start` up to `end`, and its channel."""
        ...
