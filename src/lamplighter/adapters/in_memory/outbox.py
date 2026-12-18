"""An outbox kept in memory, for tests. It refuses what the real one does."""

import dataclasses
from dataclasses import dataclass

from lamplighter.ports import (
    Clock,
    DeliveryReceipt,
    Failure,
    Outbound,
    OutboxRow,
    OutboxState,
    SentRow,
    as_saved,
    check_enqueue,
    check_give_up,
    check_receipt,
    unknown_outbound,
    utc_text,
)

_SOURCE = "Outbox/in_memory"


@dataclass
class _Row:
    outbound: Outbound
    enqueued_at: str
    state: OutboxState = "pending"
    may_have_gone: bool = False
    receipt: DeliveryReceipt | None = None
    last_failure: Failure | None = None
    reason: str | None = None
    sent_at: str | None = None


class InMemoryOutbox:
    """Keeps every row in a dict, in the order enqueued. Satisfies Outbox."""

    def __init__(self, clock: Clock, max_record_bytes: int) -> None:
        self._clock = clock
        self._max_record_bytes = max_record_bytes
        self._rows: dict[str, _Row] = {}
        # The session of each native id a receipt holds, by channel and id.
        self._sent: dict[tuple[str, str], str] = {}

    async def enqueue(self, out: Outbound) -> None | Failure:
        """Save a message to send, or find the same one already saved."""
        refused = check_enqueue(out, self._max_record_bytes, _SOURCE)
        if refused is not None:
            return refused
        saved = as_saved(Outbound, out)
        row = self._rows.get(out.out_id)
        if row is None:
            at = utc_text(self._clock.now())
            self._rows[out.out_id] = _Row(outbound=saved, enqueued_at=at)
            return None
        if row.outbound == saved:
            return None
        return _conflict("Another message is saved under this out_id.")

    async def due(self) -> tuple[Outbound, ...] | Failure:
        """Give every message still waiting to be sent, oldest first."""
        return tuple(
            dataclasses.replace(
                row.outbound,
                maybe_duplicate=row.state == "sending" or row.may_have_gone,
            )
            for row in self._rows.values()
            if row.state in ("pending", "sending")
        )

    async def start_send(self, out_id: str) -> None | Failure:
        """Save that a send of this row is about to begin."""
        row = self._rows.get(out_id)
        if row is None:
            return unknown_outbound(out_id, _SOURCE)
        if row.state in ("sent", "given_up"):
            return _ended(row)
        if row.state == "sending":
            row.may_have_gone = True
        row.state = "sending"
        return None

    async def mark_sent(self, out_id: str, receipt: DeliveryReceipt) -> None | Failure:
        """Save that the row was sent, with the channel's receipt."""
        refused = check_receipt(receipt, _SOURCE)
        if refused is not None:
            return refused
        row = self._rows.get(out_id)
        if row is None:
            return unknown_outbound(out_id, _SOURCE)
        saved = as_saved(DeliveryReceipt, receipt)
        if row.state == "sent":
            if row.receipt == saved:
                return None
            return _conflict("The message was already sent with another receipt.")
        if row.state == "given_up":
            return _ended(row)
        keys = [(saved.channel or "", native_id) for native_id in saved.native_ids]
        if any(key in self._sent for key in keys):
            return _conflict("A native id is in the receipt of another message.")
        row.state = "sent"
        row.receipt = saved
        row.sent_at = utc_text(self._clock.now())
        for key in keys:
            self._sent[key] = row.outbound.session_id
        return None

    async def mark_failed(self, out_id: str, failure: Failure) -> None | Failure:
        """Save that a send failed, so the row is tried again later."""
        row = self._rows.get(out_id)
        if row is None:
            return unknown_outbound(out_id, _SOURCE)
        if row.state in ("sent", "given_up"):
            return _ended(row)
        row.state = "pending"
        row.last_failure = failure
        if failure.effect != "none":
            row.may_have_gone = True
        return None

    async def give_up(self, out_id: str, reason: str) -> None | Failure:
        """Save that the channel will never take this message, and why."""
        refused = check_give_up(reason, _SOURCE)
        if refused is not None:
            return refused
        row = self._rows.get(out_id)
        if row is None:
            return unknown_outbound(out_id, _SOURCE)
        if row.state == "given_up" and row.reason == reason:
            return None
        if row.state != "sending":
            return _conflict(f"A {row.state} message cannot be given up.")
        row.state = "given_up"
        row.reason = reason
        return None

    async def session_of(self, channel: str, native_id: str) -> str | None | Failure:
        """Give the session of the message the channel showed with this id."""
        return self._sent.get((channel, native_id))

    async def session_of_approval(self, approval_id: str) -> str | None | Failure:
        """Give the session of the approval request with this id."""
        for row in self._rows.values():
            approval = row.outbound.approval
            if approval is not None and approval.approval_id == approval_id:
                return row.outbound.session_id
        return None

    async def rows_of(self, session_id: str) -> tuple[OutboxRow, ...] | Failure:
        """Give where each message of the session stands, oldest first."""
        return tuple(
            _outbox_row(out_id, row)
            for out_id, row in self._rows.items()
            if row.outbound.session_id == session_id
        )

    async def row(self, out_id: str) -> OutboxRow | None | Failure:
        """Give where one message stands, or None when it was never enqueued."""
        found = self._rows.get(out_id)
        return None if found is None else _outbox_row(out_id, found)

    async def sent_between(self, start: str, end: str) -> tuple[SentRow, ...] | Failure:
        """Give each message sent from `start` up to `end`, and its channel."""
        sent = [
            SentRow(_outbox_row(out_id, row), row.receipt.channel)
            for out_id, row in self._rows.items()
            if row.receipt is not None
            and row.sent_at is not None
            and start <= row.sent_at < end
        ]
        # A stable sort, so rows sent in one instant keep the order enqueued.
        return tuple(sorted(sent, key=lambda found: found.row.sent_at or ""))


def _outbox_row(out_id: str, row: _Row) -> OutboxRow:
    return OutboxRow(
        out_id=out_id,
        session_id=row.outbound.session_id,
        state=row.state,
        reason=row.reason,
        enqueued_at=row.enqueued_at,
        sent_at=row.sent_at,
        place=row.outbound.place,
    )


def _ended(row: _Row) -> Failure:
    word = "sent" if row.state == "sent" else "given up"
    return _conflict(f"The message was already {word}.")


def _conflict(message: str) -> Failure:
    return Failure(kind="conflict", effect="none", message=message, source=_SOURCE)
