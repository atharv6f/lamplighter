"""The questions to you that are open now, one at most for each session."""

from lamplighter.core.conversation_routing import OpenQuestion
from lamplighter.ports import Outbound


class OpenQuestions:
    """What the worker knows to be open, for the routing and for showing again.

    A session waits on one question at a time, so putting one replaces the
    one before. A session that waits on its child's question has it kept
    under its own id, since it is the session you talk to. Only a question
    with its `approval` can be answered by a typed code, so only those are
    given to the routing.
    """

    __slots__ = ("_open",)

    def __init__(self) -> None:
        """Start with no question open."""
        self._open: dict[str, tuple[str, Outbound]] = {}

    def put(self, session_id: str, channel: str, question: Outbound) -> None:
        """Note the question the session waits on, and its session's channel."""
        self._open[session_id] = (channel, question)

    def remove(self, session_id: str) -> None:
        """Note that the session waits on no question."""
        self._open.pop(session_id, None)

    def of(self, session_id: str) -> Outbound | None:
        """Give the question the session waits on, if any."""
        found = self._open.get(session_id)
        return None if found is None else found[1]

    def for_routing(self) -> tuple[OpenQuestion, ...]:
        """Give each open question that has its approval, in session order."""
        return tuple(
            OpenQuestion(channel, question.session_id, question.approval, root)
            for root, (channel, question) in sorted(self._open.items())
            if question.approval is not None
        )
