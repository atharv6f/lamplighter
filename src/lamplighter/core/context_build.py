"""Builds the request a model call reads, from the session's events and the front. Pure.

No clock, no store, no network and no random number: the same events,
front, settings and model always give the same request, byte for byte.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.cache_hints import hints_for
from lamplighter.core.context_settings import ContextSettings
from lamplighter.core.prompt_front import Front
from lamplighter.core.route_table import NamedModel
from lamplighter.core.token_estimate import (
    estimate,
    find_anchor,
    fixed_rate,
    front_bytes,
    messages_bytes,
)
from lamplighter.core.transcript import rebuild_messages
from lamplighter.ports import CacheHint, Event, Failure, Message, ModelRequest


@dataclass(frozen=True, slots=True)
class Built:
    """A request as the builder gives it, before the step adds its own settings.

    `size_bytes` is its size by `token_estimate`'s rules, and `estimate`
    its tokens by the session's own counts.
    """

    front: Front
    messages: tuple[Message, ...]
    cache_hints: tuple[CacheHint, ...]
    size_bytes: int
    estimate: int

    def request(self, max_output: int, deadline_ms: int, retries: int) -> ModelRequest:
        """Give the model request, with the step's output, deadline and retries."""
        return ModelRequest(
            system=self.front.system,
            messages=self.messages,
            tools=self.front.tools,
            max_output=max_output,
            cache_hints=self.cache_hints,
            deadline_ms=deadline_ms,
            retries=retries,
        )


def build_request(
    events: Sequence[Event], front: Front, context: ContextSettings, model: NamedModel
) -> Built | Failure:
    """Give the request for the next call of `model`, from the session's events.

    The history is rebuilt by `rebuild_messages`, so it gives the same
    `needs_user` and `fatal` failures. The hints are as many as the model's
    profile allows, by `hints_for`. The estimate is anchored on the newest
    count the provider gave for a request of the same model.
    """
    messages = rebuild_messages(events)
    if isinstance(messages, Failure):
        return messages
    hints = hints_for(model.profile.cache_hints, len(front.system), len(messages))
    size = front_bytes(front.tools, front.system) + messages_bytes(messages)
    anchor = find_anchor(events, model.name)
    fixed = fixed_rate(context.estimate_bytes_per_token)
    return Built(front, messages, hints, size, estimate(size, anchor, fixed))
