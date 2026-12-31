"""Asks a provider for a model's thinking in words, and does without when refused.

OpenAI gives it only to an organisation it has verified, and some models of a
provider have none to give. Both refuse the whole call for it.
"""

import re
from collections.abc import AsyncGenerator, Callable
from contextlib import aclosing

from lamplighter.ports import ErrorEvent, Failure, ModelEvent

_REFUSED = 400


class AskedForThinking:
    """Sends each call of one client, asking for thinking until that is refused.

    `about_it` finds, in the provider's own words, that a refusal is about
    the asking.
    """

    def __init__(self, about_it: re.Pattern[str]) -> None:
        """Start by asking."""
        self._about_it = about_it
        self._refused = False

    async def stream(
        self, send: Callable[[bool], AsyncGenerator[ModelEvent]]
    ) -> AsyncGenerator[ModelEvent]:
        """Yield the reply of `send(True)`, or of `send(False)` after a refusal.

        `send` makes the call, and is told whether to ask for the thinking. A
        refused call gave nothing and costs nothing, so the second is no
        retry of a reply.
        """
        if not self._refused:
            async with aclosing(send(True)) as events:
                async for event in events:
                    if isinstance(event, ErrorEvent) and self._is_about(event.failure):
                        self._refused = True
                        break
                    yield event
        if self._refused:
            async with aclosing(send(False)) as events:
                async for event in events:
                    yield event

    def _is_about(self, why: Failure) -> bool:
        detail = why.detail if isinstance(why.detail, dict) else {}
        said = str(detail.get("provider_message"))
        return detail.get("status") == _REFUSED and bool(self._about_it.search(said))
