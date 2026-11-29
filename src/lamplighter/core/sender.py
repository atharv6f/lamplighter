"""The service's sender: every session's waiting messages, each to its own channel."""

import dataclasses
import logging
from collections.abc import Callable
from dataclasses import dataclass

from lamplighter.core.chat_session import Wake
from lamplighter.core.session_channels import SessionChannels
from lamplighter.core.session_privacy import session_is_private
from lamplighter.core.session_roots import SessionRoots
from lamplighter.ports import Channel, Clock, EventLog, Failure, Outbound, Outbox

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
    terminal session with no terminal attached.
    """

    outbox: Outbox
    log: EventLog
    clock: Clock
    channels: SessionChannels
    pick: Callable[[str, str], Channel | None]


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
    - A `Failure` from a store ends the round and is returned.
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
        already sent.
        """
        if question.out_id in self._sent_here:
            return None
        channel = await self._channel_for(question.session_id)
        if channel is None or isinstance(channel, Failure):
            return channel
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
        for out in due:
            if self._stopping:
                break
            if out.session_id in failed_sessions:
                continue
            channel = await self._channel_for(out.session_id)
            if isinstance(channel, Failure):
                return channel
            if channel is None:
                continue
            name, through = channel
            went = await self._send(out, name, through)
            if isinstance(went, Failure):
                return went
            if not went:
                failed_sessions.add(out.session_id)
        return None

    async def _channel_for(
        self, session_id: str
    ) -> tuple[str, Channel] | None | Failure:
        # The channel to send the session's next message through now, if any.
        # A child's is its root's, so its root's chat is picked and its
        # root's privacy holds.
        root = await self._roots.root_of(session_id)
        if isinstance(root, Failure):
            return root
        name = await self._parts.channels.channel_of(root)
        if name is None or isinstance(name, Failure):
            return name
        if name in self._stopped:
            return None
        if self._held_until.get(name, 0.0) > self._parts.clock.monotonic():
            return None
        through = self._parts.pick(name, root)
        if through is None:
            return None
        if through.capabilities.leaves_mac:
            events = await self._parts.log.read(root, 0)
            if isinstance(events, Failure):
                return events
            if session_is_private(events):
                if root not in self._held_told:
                    _log.warning("%s Session %s.", HELD_PRIVATE, root[:8])
                    self._held_told.add(root)
                return None
        return name, through

    async def _send(self, out: Outbound, name: str, through: Channel) -> bool | Failure:
        # False when the send failed, so the session's later messages wait.
        # A message given up never will be shown, so the next one may go.
        outbox = self._parts.outbox
        started = await outbox.start_send(out.out_id)
        if isinstance(started, Failure):
            return started
        sent = await through.send(out)
        if not isinstance(sent, Failure):
            marked = await outbox.mark_sent(out.out_id, sent)
            if isinstance(marked, Failure):
                return marked
            self._sent_here.add(out.out_id)
            return True
        if sent.kind == "invalid_input":
            saved = await outbox.give_up(out.out_id, sent.message[:MOST_REASON])
        else:
            saved = await outbox.mark_failed(out.out_id, sent)
        if isinstance(saved, Failure):
            return saved
        self._note_failure(name, sent)
        return sent.kind == "invalid_input"

    def _note_failure(self, name: str, failure: Failure) -> None:
        if failure.kind == "throttled":
            wait_s = (failure.retry_after_ms or 1_000) / 1_000
            self._held_until[name] = self._parts.clock.monotonic() + wait_s
        elif failure.kind in ("fatal", "denied"):
            self._stopped[name] = failure.message
        _log.warning("A message to %s failed: %s", name, failure.kind)
