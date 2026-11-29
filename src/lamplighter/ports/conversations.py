"""The port that remembers the current session of each conversation of a channel."""

from typing import Protocol

from lamplighter.ports.event_check import invalid
from lamplighter.ports.failure import Failure
from lamplighter.ports.value_rules import is_channel, is_id, is_native_text


class Conversations(Protocol):
    """The current session of each conversation of a channel.

    Callers can rely on this:

    - `set_current` is forced to the drive before it returns. Setting the
      session a pair already has changes nothing and succeeds.
    - `current` gives the last session set for the pair, or None.
    - A channel, conversation or session id that breaks its rule is
      `invalid_input`, and nothing is written.
    - An expected failure is returned, never raised.
    """

    async def current(self, channel: str, conversation: str) -> str | None | Failure:
        """Give the session that the conversation's messages now go to."""
        ...

    async def set_current(
        self, channel: str, conversation: str, session_id: str
    ) -> None | Failure:
        """Make a session the one that the conversation's messages go to."""
        ...


def check_conversation(
    channel: str, conversation: str, session_id: str | None, source: str
) -> Failure | None:
    """Give `invalid_input` for a pair or session that breaks its rule, or None."""
    if not is_channel(channel):
        return invalid("The channel breaks the channel rule.", source)
    if not is_native_text(conversation):
        return invalid("A conversation must be 1 to 256 long.", source)
    if session_id is not None and not is_id(session_id):
        return invalid("The session id breaks the id rule.", source)
    return None
