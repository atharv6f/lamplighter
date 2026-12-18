"""The parts of a move of a session's replies, built from the running service."""

from lamplighter.adapters.telegram import conversation_of
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.reply_place import ReplyPlaceParts
from lamplighter.app.owner import Owner
from lamplighter.core import Held


def wire_reply_place(sources: WireSources) -> ReplyPlaceParts | None:
    """Give the parts in the service, and none in the reader, which moves nothing."""
    service = sources.service
    if service is None:
        return None
    settings = service.settings
    return ReplyPlaceParts(
        phone=lambda: _phone_chat(settings),
        conversations=service.opened.conversations,
        question_of=service.questions.of,
        show_again=service.sender.show_again,
    )


def _phone_chat(settings: Held[Owner]) -> str | None:
    # Read at each move, so a phone paired or unpaired since counts at once.
    user_id = settings.get().telegram_user_id
    return None if user_id is None else conversation_of(user_id)
