"""The current session of each conversation, kept in memory, for tests."""

from lamplighter.ports import Failure, check_conversation

_SOURCE = "Conversations/in_memory"


class InMemoryConversations:
    """Keeps each pair's session in a dict. Satisfies Conversations."""

    def __init__(self) -> None:
        self._current: dict[tuple[str, str], str] = {}

    async def current(self, channel: str, conversation: str) -> str | None | Failure:
        """Give the session that the conversation's messages now go to."""
        refused = check_conversation(channel, conversation, None, _SOURCE)
        if refused is not None:
            return refused
        return self._current.get((channel, conversation))

    async def set_current(
        self, channel: str, conversation: str, session_id: str
    ) -> None | Failure:
        """Make a session the one that the conversation's messages go to."""
        refused = check_conversation(channel, conversation, session_id, _SOURCE)
        if refused is not None:
            return refused
        self._current[(channel, conversation)] = session_id
        return None
