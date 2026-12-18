"""The reply place parts of the tests' link, which has no phone paired."""

from lamplighter.adapters.in_memory import InMemoryConversations
from lamplighter.app.link.reply_place import ReplyPlaceParts
from lamplighter.ports import Failure, Outbound
from tests.loop_kit import Loop


async def _never_shown(question: Outbound) -> Failure | None:
    raise AssertionError("the tests' link has no question open to show again")


def reply_place_parts(loop: Loop) -> ReplyPlaceParts:
    """Give the parts of a link with no phone paired and no question open."""
    del loop
    return ReplyPlaceParts(
        phone=lambda: None,
        conversations=InMemoryConversations(),
        question_of=lambda session_id: None,
        show_again=_never_shown,
    )
