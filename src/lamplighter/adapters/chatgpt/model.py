"""The model client that calls a model with your ChatGPT plan."""

import contextlib
from collections.abc import AsyncGenerator

from lamplighter.adapters.chatgpt.plan import ChatGptPlan
from lamplighter.adapters.chatgpt.tokens import NOT_SIGNED_IN, failed
from lamplighter.ports import (
    ErrorEvent,
    Failure,
    ModelClient,
    ModelEvent,
    ModelProfile,
    ModelRequest,
)

_UNAUTHORISED = 401


class PlanModel:
    """One model of your plan, called once its sign-in is good. Satisfies ModelClient.

    `inner` makes the call, with the access token the plan holds then.
    """

    def __init__(self, inner: ModelClient, plan: ChatGptPlan | None) -> None:
        """Take what calls the model, and the plan, or None where none is held."""
        self._inner = inner
        self._plan = plan

    @property
    def profile(self) -> ModelProfile:
        """The profile given when the inner client was built."""
        return self._inner.profile

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        """Renew the sign-in if it has to be, then send the request."""
        why = await self._ready()
        if why is not None:
            yield ErrorEvent(failure=why, model_reported=None, skipped=0)
            return
        # Closed with this stream, so a caller that stops part way ends the call.
        async with contextlib.aclosing(self._inner.stream(request)) as events:
            async for event in events:
                if isinstance(event, ErrorEvent):
                    self._learn(event.failure)
                yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        """Give what the inner client does: a plan has no exact count."""
        return await self._inner.count_tokens(request)

    async def _ready(self) -> Failure | None:
        if self._plan is None:
            return failed("needs_user", NOT_SIGNED_IN)
        return await self._plan.ready()

    def _learn(self, why: Failure) -> None:
        # OpenAI may end a token before its hour is over. The next call then
        # gets a new one, or says that you have to sign in again.
        detail = why.detail if isinstance(why.detail, dict) else {}
        if self._plan is not None and detail.get("status") == _UNAUTHORISED:
            self._plan.refuse()
