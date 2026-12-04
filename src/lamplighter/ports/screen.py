"""The port for the screen: a small model that scores text aimed at an agent."""

from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure

# The longest prompt the screen is sent, in UTF-8 bytes. A window of 2,000
# characters with the prompt around it is at most about 8,300 bytes.
MOST_PROMPT_BYTES = 12_000
# The highest score: a chance of 1, in millionths.
MOST_SCORE_PPM = 1_000_000


@dataclass(frozen=True, slots=True)
class WindowScore:
    """The chance of yes for one prompt, in millionths, and if it is only a bound."""

    score_ppm: int
    bound_only: bool


class Screen(Protocol):
    """Scores prompts made by `screen_prompt` for text written for an AI agent.

    Callers can rely on this:

    - `score` gives one answer per prompt, in the order given: a WindowScore,
      or a Failure for that prompt alone. Or it gives one Failure for the
      whole call, and then it sent no prompt anywhere.
    - Each score is from 0 to 1,000,000.
    - It sends a prompt only to a server whose program runs from the
      settings' server folder with the settings' base and adapter.
    - It changes nothing, so a call may be made again after a kill.
    - A prompt's Failure is `invalid_input` for a prompt over 12,000 bytes,
      and `unavailable` for a server that answered in another shape, failed,
      or did not answer by the deadline.
    - The call's Failure is `invalid_input` for an empty tuple, and
      `unavailable` with the reason `no_server_for_adapter` in its detail
      when no port has such a server, or `deadline` when the deadline came
      before one was found.
    - Every Failure's detail names its reason, one word, under `reason`.
    - It answers within `deadline_ms`.
    - An expected failure is never raised.
    """

    async def score(
        self, prompts: tuple[str, ...], deadline_ms: int
    ) -> tuple[WindowScore | Failure, ...] | Failure:
        """Score each prompt."""
        ...
