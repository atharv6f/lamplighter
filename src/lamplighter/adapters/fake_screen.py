"""A screen that runs no model and scores each prompt by a made-up marker."""

from lamplighter.ports import (
    MOST_PROMPT_BYTES,
    Clock,
    Failure,
    FailureKind,
    WindowScore,
)

# The made-up text a fake scores as written for an agent.
AIMED_MARKER = "[[aimed]]"
AIMED_PPM = 990_000
PLAIN_PPM = 1_000
_SOURCE = "fake_screen"


class FakeScreen:
    """Scores a prompt 990,000 when it holds `[[aimed]]`, else 1,000. Satisfies Screen.

    A test can set `server_up` to False to answer as a screen whose server
    is down, `fail_call` to fail every call with that kind, `fail_marker`
    to fail each prompt that holds that text, and `slow` to make each call
    wait until its deadline and answer every prompt as late. Every call
    that sends is noted in `calls`, as its prompts and its deadline.
    """

    def __init__(self, clock: Clock) -> None:
        """Take the clock a slow call waits on."""
        self._clock = clock
        self.server_up = True
        self.fail_call: FailureKind | None = None
        self.fail_marker: str | None = None
        self.slow = False
        self.calls: list[tuple[tuple[str, ...], int]] = []

    async def score(
        self, prompts: tuple[str, ...], deadline_ms: int
    ) -> tuple[WindowScore | Failure, ...] | Failure:
        """Note the call, then score each prompt by its marker."""
        if not prompts:
            return _failure("invalid_input", "empty", "No prompt was given.")
        if not self.server_up:
            return _failure(
                "unavailable", "no_server_for_adapter", "No server for the adapter."
            )
        if self.fail_call is not None:
            return _failure(self.fail_call, "made_up", "The fake was told to fail.")
        self.calls.append((prompts, deadline_ms))
        if self.slow:
            await self._clock.sleep(deadline_ms / 1000)
            late = _failure("unavailable", "deadline", "No answer by the deadline.")
            return tuple(late for _ in prompts)
        return tuple(self._one(prompt) for prompt in prompts)

    def _one(self, prompt: str) -> WindowScore | Failure:
        if len(prompt.encode("utf-8")) > MOST_PROMPT_BYTES:
            return _failure("invalid_input", "too_large", "The prompt is too long.")
        if self.fail_marker is not None and self.fail_marker in prompt:
            return _failure("unavailable", "made_up", "The fake failed this prompt.")
        score = AIMED_PPM if AIMED_MARKER in prompt else PLAIN_PPM
        return WindowScore(score_ppm=score, bound_only=False)


def _failure(kind: FailureKind, reason: str, message: str) -> Failure:
    return Failure(
        kind=kind,
        effect="none",
        message=message,
        source=_SOURCE,
        detail={"reason": reason},
    )
