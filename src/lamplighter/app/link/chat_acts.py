"""Lets a chat read and change what the app's own pages do, through the same acts.

A chat has no power of its own over Lamplighter: it asks for the act a page sends,
which meets the same checks and takes the same yes.
"""

from dataclasses import dataclass, replace
from typing import Any, cast

from lamplighter.app.link.act_runner import ActLook, ActRunner
from lamplighter.app.link.chat_model import A_CHAT
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.handlers import READS
from lamplighter.ports import Failure, IdSource, JsonObject
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import ConfirmLevel


@dataclass(frozen=True)
class ChatActs:
    """The reads and acts of the owner link, for a tool call in a chat."""

    context: LinkContext
    runner: ActRunner
    ids: IdSource

    async def read[T](
        self, call: str, params: object, gives: type[T]
    ) -> T | Refusal | Failure:
        """Give what the read `call` gives a page, which is a `gives`."""
        found = await READS[call](self.context, params)
        if isinstance(found, Refusal | Failure):
            return found
        if not isinstance(found, gives):
            raise TypeError(f"{call} gives no {gives.__name__}")
        return found

    async def look(self, call: str, params: object) -> ActLook | Refusal | Failure:
        """Say what the act would take now. It changes nothing."""
        return await self.runner.look(call, params, A_CHAT)

    async def do(
        self, call: str, params: object, given: ConfirmLevel
    ) -> JsonObject | Refusal | Failure:
        """Run the act once, on the yes `given`, under a request id of its own."""
        asked = replace(cast(Any, params), request_id=self.ids.new_id())
        return await self.runner.run_on_your_yes(call, asked, A_CHAT, given)
