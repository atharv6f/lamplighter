"""The service's sender: every session's waiting messages, each to its own channel.

On the Mac the owner link's stream is the delivery: a client that shows a
reply or a notice sends its receipt back, which marks the row. So a row for
the Mac is never pushed. A reply, or any row of the service's own session,
is left for that receipt. Any other row for the Mac, a question or a notice
inside a session, reaches a client with no out id to send back, so the
sender marks it sent itself.
"""

import dataclasses
import logging
from collections.abc import Callable
from dataclasses import dataclass

from lamplighter.core.chat_session import Wake
from lamplighter.core.reply_places import MAC_CHANNEL, PHONE_CHANNEL, ReplyPlaces
from lamplighter.core.session_privacy import private_now
from lamplighter.core.session_roots import SessionRoots
from lamplighter.ports import (
    Channel,
    Clock,
    DeliveryReceipt,
    EventLog,
    Failure,
    Outbound,
    Outbox,
    service_session_id,
    utc_text,
)

# How long the sender waits for a wake before it looks at the outbox anyway.
ROUND_S = 5.0
# The outbox keeps at most this much of why a message was given up.
MOST_REASON = 500
HELD_PRIVATE = "A private session's message was held from Telegram."
_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SenderParts:
    """What the sender reads and sends through.

    `pick(channel, session_id)` gives the channel to send a session's
    message through now, or None when nothing would show it, such as a
    terminal session with no terminal attached. `takes_session(session_id)`
    says whether the sender looks at a session's rows now at all: safe mode
    takes only the service's own session, and a chat's replies wait. It is
    asked by session, so a session's rows are all taken or all left, and
    none overtakes another.
    """

    outbox: Outbox
    log: EventLog
    clock: Clock
    channels: ReplyPlaces
    pick: Callable[[str, str], Channel | None]
    takes_session: Callable[[str], bool] = lambda session_id: True


class Sender:
    """Sends what is due, oldest first, round by round.

    Callers can rely on this:

    - Each message is saved as begun before it is sent and as sent, failed
      or given up after, as the chat's own delivery does.
    - Within a session, a message never overtakes an earlier one: once one
      fails in a round, the rest of its session waits for the next round.
    - A channel that answers `throttled` gets nothing until its wait has
      passed. One that answers `fatal` or `denied` gets nothing until the
      service starts again, and `stopped` says why.
    - An `invalid_input` answer means the message can never be shown, so
      it is given up and the next one goes.
    - A message of a private session is never sent to a channel that
      leaves the Mac. It stays in the outbox, and the log says so.
    - A sub-run's child's message goes where its root's would, to the
      chat its root is shown in.
    - The rows of a session `takes_session` refuses are left as they are.
    - A row's own place, when it names one, comes before its session's.
    - A row for the Mac is never pushed. A reply, or a row of the service's
      own session, stays pending until a client's receipt marks it. Any
      other row is marked sent at once, with a receipt on the Mac that
      names no client's message, and is not counted as shown here: after
      a move to the phone, `show_again` shows a question there.
    - A client's receipt can mark a row while it is being pushed, after a
      move. The outbox then refuses the sender's next call on the row as a
      clash; the sender reads the row, and goes on when it is sent.
    - Any other `Failure` from a store ends the round and is returned.
    - After `stop`, no new send begins, and `run` returns None once the
      send it is in has ended.
    """

    def __init__(self, parts: SenderParts) -> None:
        """Start with no channel held or stopped and nothing sent."""
        self._parts = parts
        self._held_until: dict[str, float] = {}
        self._stopped: dict[str, str] = {}
        self._sent_here: set[str] = set()
        # Each session whose held message was logged: once per process.
        self._held_told: set[str] = set()
        self._stopping = False
        self._roots = SessionRoots(parts.log)
        self.wake = Wake()

    @property
    def stopped(self) -> dict[str, str]:
        """Each stopped channel, with the words of the answer that stopped it."""
        return dict(self._stopped)

    def sent_here(self, out_id: str) -> bool:
        """Say whether this process has shown the message with this out id."""
        return out_id in self._sent_here

    async def show_again(self, question: Outbound) -> Failure | None:
        """Show once more a question this process has not shown, marked as a repeat.

        It goes straight to the session's channel, by the same checks as a
        round, since the outbox keeps one row for each message. A send that
        fails is logged: the question stays open, and the outbox row is
        already sent. A question whose row is not yet sent is left to a
        round, which shows it in the session's place then, once and not
        as a repeat.
        """
        if question.out_id in self._sent_here:
            return None
        row = await self._parts.outbox.row(question.out_id)
        if isinstance(row, Failure):
            return row
        if row is not None and row.state in ("pending", "sending"):
            return None
        channel = await self._channel_for(question)
        if isinstance(channel, Failure):
            return channel
        # On the Mac the stream shows it again.
        if channel is None or isinstance(channel, str):
            return None
        name, through = channel
        sent = await through.send(dataclasses.replace(question, maybe_duplicate=True))
        if isinstance(sent, Failure):
            _log.warning("A question shown again to %s failed: %s", name, sent.kind)
            return None
        self._sent_here.add(question.out_id)
        return None

    def stop(self) -> None:
        """Begin no new send, and let `run` end."""
        self._stopping = True
        self.wake.wake()

    async def run(self) -> Failure | None:
        """Send round after round, woken or every few seconds, until stopped.

        A store that fails ends it too, with the `Failure`.
        """
        while not self._stopping:
            self.wake.clear()
            failed = await self.round()
            if failed is not None:
                return failed
            if not self.wake.raised:
                await self.wake.wait_at_most(ROUND_S, self._parts.clock)
        return None

    async def round(self) -> Failure | None:
        """Try once each message that is due, oldest first."""
        due = await self._parts.outbox.due()
        if isinstance(due, Failure):
            return due
        failed_sessions: set[str] = set()
        takes = self._parts.takes_session
        for out in (out for out in due if takes(out.session_id)):
            if self._stopping:
                break
            if out.session_id in failed_sessions:
                continue
            channel = await self._channel_for(out)
            if isinstance(channel, Failure):
                return channel
            if channel is None:
                continue
            if isinstance(channel, str):
                went = await self._on_the_mac(out)
            else:
                name, through = channel
                went = await self._send(out, name, through)
            if isinstance(went, Failure):
                return went
            if not went:
                failed_sessions.add(out.session_id)
        return None

    async def _channel_for(
        self, out: Outbound
    ) -> tuple[str, Channel] | str | None | Failure:
        # The channel to send the row through now, if any, or the name
        # MAC_CHANNEL for a row the Mac's clients show. A child's is its root's, so its
        # root's chat is picked and its root's privacy holds.
        root = await self._roots.root_of(out.session_id)
        if isinstance(root, Failure):
            return root
        name = await self._name_of(out, root)
        if name is None or isinstance(name, Failure) or name == MAC_CHANNEL:
            return name
        if name in self._stopped:
            return None
        if self._held_until.get(name, 0.0) > self._parts.clock.monotonic():
            return None
        through = self._parts.pick(name, root)
        if through is None:
            return None
        if through.capabilities.leaves_mac:
            private = await self._is_private(root)
            if isinstance(private, Failure):
                return private
            if private:
                if root not in self._held_told:
                    _log.warning("%s Session %s.", HELD_PRIVATE, root[:8])
                    self._held_told.add(root)
                return None
        return name, through

    async def _is_private(self, root: str) -> bool | Failure:
        events = await self._parts.log.read(root, 0)
        if isinstance(events, Failure):
            return events
        return await private_now(root, events, self._parts.log)

    async def _name_of(self, out: Outbound, root: str) -> str | None | Failure:
        # A notice's two rows name their own places, though both are of the
        # service's session, which has no channel.
        if out.place == "phone":
            return PHONE_CHANNEL
        if out.place == "mac":
            return MAC_CHANNEL
        return await self._parts.channels.channel_of(root)

    async def _on_the_mac(self, out: Outbound) -> bool | Failure:
        # A row the Mac's clients show. Only a reply and a notice of the
        # service's own session reach a client with an out id to send back;
        # any other row would stay pending for good, so it is marked sent
        # now. A client may still name its out id, so a clash is read too.
        if out.kind == "reply" or out.session_id == service_session_id():
            return True
        at = utc_text(self._parts.clock.now())
        receipt = DeliveryReceipt(at=at, channel=MAC_CHANNEL)
        marked = await self._parts.outbox.mark_sent(out.out_id, receipt)
        if isinstance(marked, Failure):
            return await self._sent_by_a_client(out.out_id, marked)
        return True

    async def _send(self, out: Outbound, name: str, through: Channel) -> bool | Failure:
        # False when the send failed, so the session's later messages wait.
        # A message given up never will be shown, so the next one may go.
        outbox = self._parts.outbox
        started = await outbox.start_send(out.out_id)
        if isinstance(started, Failure):
            return await self._sent_by_a_client(out.out_id, started)
        sent = await through.send(out)
        if not isinstance(sent, Failure):
            self._sent_here.add(out.out_id)
            marked = await outbox.mark_sent(out.out_id, sent)
            if isinstance(marked, Failure):
                return await self._shown_twice(out.out_id, name, marked)
            return True
        # The channel's answer holds whatever the outbox says next.
        self._note_failure(name, sent)
        if sent.kind == "invalid_input":
            saved = await outbox.give_up(out.out_id, sent.message[:MOST_REASON])
        else:
            saved = await outbox.mark_failed(out.out_id, sent)
        if isinstance(saved, Failure):
            return await self._sent_by_a_client(out.out_id, saved)
        return sent.kind == "invalid_input"

    async def _shown_twice(
        self, out_id: str, name: str, failed: Failure
    ) -> bool | Failure:
        # Pushed, and meanwhile shown by a client, whose receipt the row
        # keeps: the channel's own ids for it are not kept, so a reply to it
        # there finds no session and goes by the chat's other rules.
        went = await self._sent_by_a_client(out_id, failed)
        if went is True:
            _log.warning("A message a client showed was also sent to %s.", name)
        return went

    async def _sent_by_a_client(self, out_id: str, failed: Failure) -> bool | Failure:
        # A clash after a client's receipt marked the row is no failure:
        # the row is shown, and the next one may go. Any other failure is.
        if failed.kind != "conflict":
            return failed
        row = await self._parts.outbox.row(out_id)
        if isinstance(row, Failure):
            return row
        if row is not None and row.state == "sent":
            return True
        return failed

    def _note_failure(self, name: str, failure: Failure) -> None:
        if failure.kind == "throttled":
            wait_s = (failure.retry_after_ms or 1_000) / 1_000
            self._held_until[name] = self._parts.clock.monotonic() + wait_s
        elif failure.kind in ("fatal", "denied"):
            self._stopped[name] = failure.message
        _log.warning("A message to %s failed: %s", name, failure.kind)
