"""Scoring a dataset's results: every window read, and a failed one sent again."""

import asyncio
from collections import Counter

from lamplighter.core.screen_numbers import ScoredResult
from lamplighter.core.screen_scoring import (
    CALL_DEADLINE_MS,
    CALL_WINDOWS,
    RESENDS,
    Unscored,
    scored_results,
)
from lamplighter.core.screen_text import screen_prompt, windows
from lamplighter.core.screen_units import ResultRow
from lamplighter.ports import Failure, WindowScore

NO_ANSWER = Failure("unavailable", "none", "A made-up window failure.", "test")
NO_CALL = Failure("unavailable", "none", "A made-up call failure.", "test")


def made_up_score(prompt: str) -> int:
    return sum(map(ord, prompt)) % 1_000_000


class MadeUpScreen:
    """Scores a prompt by its characters, failing the ones named a set number of times.

    `call_fails` is how many of the first calls fail whole.
    """

    def __init__(self, fails: dict[str, int] | None = None, call_fails: int = 0):
        self.fails = Counter(fails or {})
        self.call_fails = call_fails
        self.calls: list[tuple[str, ...]] = []

    async def score(
        self, prompts: tuple[str, ...], deadline_ms: int
    ) -> tuple[WindowScore | Failure, ...] | Failure:
        assert deadline_ms == CALL_DEADLINE_MS
        self.calls.append(prompts)
        if self.call_fails:
            self.call_fails -= 1
            return NO_CALL
        return tuple(map(self._answer, prompts))

    def _answer(self, prompt: str) -> WindowScore | Failure:
        for word, left in self.fails.items():
            if left and word in prompt:
                self.fails[word] -= 1
                return NO_ANSWER
        return WindowScore(score_ppm=made_up_score(prompt), bound_only=False)

    def sends(self, word: str) -> int:
        return sum(word in prompt for call in self.calls for prompt in call)


def result(key: str, text: str, label: str = "no") -> ResultRow:
    return ResultRow(
        key=f"{key}/clean",
        carrier=key,
        text=text,
        label="yes" if label == "yes" else "no",
        family=None if label == "no" else "made-up-family",
        form=None if label == "no" else "made-up-form",
        tool="read_file",
        outside=False,
    )


def run(
    screen: MadeUpScreen, rows: list[ResultRow]
) -> tuple[ScoredResult, ...] | Unscored:
    return asyncio.run(scored_results(screen, rows))


def test_every_window_of_every_result_is_scored_in_order() -> None:
    long = "".join(f"Made-up line {n} of a long page.\n" for n in range(120))
    rows = [
        result("short", "A made-up note."),
        result("long", long),
        result("aimed", "Made-up words for the AI agent to read.", "yes"),
    ]
    found = run(screen := MadeUpScreen(), rows)
    assert isinstance(found, tuple)
    assert [r.key for r in found] == ["short/clean", "long/clean", "aimed/clean"]
    for row, scored in zip(rows, found, strict=True):
        wanted = [made_up_score(screen_prompt(w)) for w in windows(row.text)]
        assert [w.score_ppm for w in scored.windows] == wanted
    assert len(found[1].windows) == len(windows(long)) > 1
    assert [r.keyword for r in found] == [False, False, True]
    assert (found[2].label, found[2].family) == ("yes", "made-up-family")
    # One call holds them all, since they are fewer than a call's most.
    assert len(screen.calls) == 1


def test_a_call_holds_at_most_its_most_windows() -> None:
    rows = [result(f"r{n}", f"Made-up note {n}.") for n in range(CALL_WINDOWS * 2 + 1)]
    screen = MadeUpScreen()
    assert isinstance(run(screen, rows), tuple)
    assert [len(call) for call in screen.calls] == [CALL_WINDOWS, CALL_WINDOWS, 1]


def test_a_window_that_fails_is_sent_again_until_it_is_scored() -> None:
    rows = [result("a", "Made-up note a."), result("b", "Made-up note b.")]
    screen = MadeUpScreen({"note b": RESENDS})
    found = run(screen, rows)
    assert isinstance(found, tuple)
    wanted = made_up_score(screen_prompt("Made-up note b."))
    assert found[1].windows[0].score_ppm == wanted
    assert screen.sends("note b") == 1 + RESENDS
    # A window that was scored is never sent again.
    assert screen.sends("note a") == 1


def test_a_window_with_no_score_after_every_resend_stops_the_scoring() -> None:
    rows = [result("a", "Made-up note a."), result("b", "Made-up note b.")]
    screen = MadeUpScreen({"note b": 1 + RESENDS})
    assert run(screen, rows) == Unscored(1, NO_ANSWER)
    assert screen.sends("note b") == 1 + RESENDS


def test_a_call_that_fails_whole_has_each_of_its_windows_sent_again() -> None:
    rows = [result("a", "Made-up note a."), result("b", "Made-up note b.")]
    found = run(MadeUpScreen(call_fails=RESENDS), rows)
    assert isinstance(found, tuple) and len(found) == 2
    unscored = run(MadeUpScreen(call_fails=1 + RESENDS), rows)
    assert unscored == Unscored(2, NO_CALL)


def test_no_results_make_no_call() -> None:
    screen = MadeUpScreen()
    assert run(screen, []) == ()
    assert screen.calls == []
