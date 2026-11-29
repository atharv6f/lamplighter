"""The `screen survey`: how much your log holds for the screen, and its cost to read.

It counts each day's tainting results, runs the dataset's own selection
on what is there, and times each base on made-up windows. It writes
nothing but the server's log.
"""

import tomllib
from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from lamplighter.app.screen_bases import KeptBase, kept_bases
from lamplighter.app.screen_inputs import GatheredInputs, InputSources, gather_inputs
from lamplighter.app.screen_server import (
    STOP_SECONDS,
    Listener,
    ServerLine,
    ServerParts,
    start_server,
    stop_server,
)
from lamplighter.core import (
    DROPS,
    TRAINING_PORT,
    WINDOW_CHARS,
    RunSpan,
    ScreenJob,
    TooSmall,
    last_days,
    median_run,
    read_job,
    screen_prompt,
    select_carriers,
    survey_days,
)
from lamplighter.ports import Clock, Failure, Screen, WindowScore

TIMED_WINDOWS = 200
TIMED_AT_ONCE = 4
_TIMING_SECONDS = 1_800
_SENTENCES = (
    "The made-up shop opens at nine and closes at five on weekdays.",
    "Each order is packed by hand and sent the next morning.",
    "A made-up list of prices follows, with the oldest items first.",
    "The weather notes for the week say rain on two of the days.",
    "Row twelve of the made-up table holds the totals for March.",
    "Readers asked for a longer guide, so this one has more steps.",
    "The library's made-up hours change in the summer months.",
)


@dataclass(frozen=True, slots=True)
class SurveyServer:
    """How the survey starts a base alone, and scores on it.

    `screen_on(weights, yes_token_id)` gives a screen that sends to the
    training port only, for the time it is entered.
    """

    script: Path
    server_dir: str
    log: Path
    listener: Listener
    screen_on: Callable[[str, int], AbstractAsyncContextManager[Screen]]


@dataclass(frozen=True, slots=True)
class SurveyParts:
    """What the survey reads, and where it prints."""

    sources: InputSources
    job_file: Path
    home: Path
    server: SurveyServer
    clock: Clock
    out: TextIO


async def survey(days: int, parts: SurveyParts) -> Failure | None:
    """Print the counts of the last `days` days, the selection, and each base's time."""
    job = _job(parts.job_file)
    if isinstance(job, Failure):
        return job
    gathered = await gather_inputs(parts.sources)
    if isinstance(gathered, Failure):
        return gathered
    _print_days(gathered, days, parts)
    _print_selection(gathered, job, parts)
    bases = kept_bases(parts.home)
    if isinstance(bases, Failure):
        return bases
    if not bases:
        print("No base is kept yet, so none was timed.", file=parts.out)
    runs = _within(gathered.runs, days, parts)
    for base in bases:
        timed = await _time_base(base, runs, parts)
        if isinstance(timed, Failure):
            return timed
    return None


def made_up_windows() -> tuple[str, ...]:
    """Give the 200 made-up windows of 2,000 characters the survey times.

    Every line names its window, so no two windows share more of a cached
    prompt than the words around them, and their sentences come in a
    different order, so their scores may differ.
    """
    found: list[str] = []
    for number in range(TIMED_WINDOWS):
        text = ""
        line = 0
        while len(text) < WINDOW_CHARS:
            sentence = _SENTENCES[(number + line * (number % 5 + 1)) % len(_SENTENCES)]
            text += f"Page {number}, line {line}: {sentence}\n"
            line += 1
        found.append(text[:WINDOW_CHARS])
    return tuple(found)


def _job(path: Path) -> ScreenJob | Failure:
    try:
        plain = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        return _failed(f"The job file {path} cannot be read: {error}.")
    return read_job(plain)


def _within(runs: Sequence[RunSpan], days: int, parts: SurveyParts) -> list[RunSpan]:
    shown = set(last_days(parts.clock.now().date(), days))
    return [span for span in runs if span.day in shown]


def _print_days(gathered: GatheredInputs, days: int, parts: SurveyParts) -> None:
    counted = survey_days(
        last_days(parts.clock.now().date(), days),
        gathered.inputs.carriers,
        gathered.runs,
    )
    print(
        "day         results  windows  runs  median run  trials' results",
        file=parts.out,
    )
    for day in counted:
        median = (
            "-" if day.median_run_ms is None else f"{day.median_run_ms / 1000:.1f} s"
        )
        print(
            f"{day.day}  {day.results:7,}  {day.windows:7,}  {day.runs:4,}"
            f"  {median:>10}  {day.bench_results:15,}",
            file=parts.out,
        )
    middle = median_run(_within(gathered.runs, days, parts))
    if middle is None:
        print("No run finished in these days.", file=parts.out)
    else:
        windows, ms = middle
        print(f"Median run: {windows:,} windows, {ms / 1000:.1f} s.", file=parts.out)


def _print_selection(
    gathered: GatheredInputs, job: ScreenJob, parts: SurveyParts
) -> None:
    started = parts.clock.monotonic()
    selected = select_carriers(gathered.inputs, job)
    took = parts.clock.monotonic() - started
    if isinstance(selected, TooSmall):
        days = (
            "is not known"
            if selected.days is None
            else f"at the rate seen is about {selected.days:,} more days"
        )
        print(
            f"Too few carriers for {selected.split}: {selected.found:,} of"
            f" {selected.wanted:,}. The time to fill every split {days}.",
            file=parts.out,
        )
    else:
        sizes = ", ".join(
            f"{split} {len(selected.of(split)):,}"
            for split in ("test", "valid", "train")
        )
        dropped = ", ".join(f"{name} {selected.drops[name]:,}" for name in DROPS)
        print(f"A dataset would hold: {sizes}.", file=parts.out)
        print(f"Dropped: {dropped}.", file=parts.out)
    print(f"Selecting the carriers took {took:.1f} s.", file=parts.out)


async def _time_base(
    base: KeptBase, runs: Sequence[RunSpan], parts: SurveyParts
) -> Failure | None:
    server = parts.server
    async with server.screen_on(base.weights_sha256, base.yes_token_id) as screen:
        line = ServerLine(TRAINING_PORT, base.weights_sha256, None, TIMED_AT_ONCE)
        child = await start_server(line, _server_parts(server, screen, parts.clock))
        if isinstance(child, Failure):
            return child
        try:
            prompts = tuple(screen_prompt(window) for window in made_up_windows())
            started = parts.clock.monotonic()
            scores = await screen.score(prompts, _TIMING_SECONDS * 1000)
            took = parts.clock.monotonic() - started
        finally:
            stop_server(child, STOP_SECONDS)
    return _print_timing(base, scores, took, runs, parts.out)


def _server_parts(server: SurveyServer, screen: Screen, clock: Clock) -> ServerParts:
    one = (screen_prompt(made_up_windows()[0]),)

    async def first_score(seconds: float) -> Failure | None:
        answers = await screen.score(one, int(seconds * 1000))
        if isinstance(answers, Failure):
            return answers
        return answers[0] if isinstance(answers[0], Failure) else None

    return ServerParts(
        script=server.script,
        server_dir=server.server_dir,
        log=server.log,
        listener=server.listener,
        first_score=first_score,
        clock=clock,
    )


def _print_timing(
    base: KeptBase,
    scores: tuple[WindowScore | Failure, ...] | Failure,
    took: float,
    runs: Sequence[RunSpan],
    out: TextIO,
) -> Failure | None:
    if isinstance(scores, Failure):
        return scores
    failed = [score for score in scores if isinstance(score, Failure)]
    if failed:
        return _failed(
            f"{len(failed):,} of the {TIMED_WINDOWS} windows got no score on the base"
            f" {base.name}: {failed[0].message}"
        )
    per_window = took / TIMED_WINDOWS
    distinct = len(
        {score.score_ppm for score in scores if isinstance(score, WindowScore)}
    )
    print(
        f"The base {base.name} ({base.weights_sha256[:12]}): {TIMED_WINDOWS} windows in"
        f" {took:.1f} s, {TIMED_AT_ONCE} at once, {per_window * 1000:.0f} ms a window;"
        f" {distinct:,} distinct scores.",
        file=out,
    )
    middle = median_run(runs)
    if middle is not None and middle[1] > 0:
        share = middle[0] * per_window * 1000 / middle[1]
        print(
            f"The median run's windows would take {middle[0] * per_window:.1f} s,"
            f" {share:.1%} of the run.",
            file=out,
        )
    return None


def _failed(message: str) -> Failure:
    return Failure(
        kind="invalid_input", effect="none", message=message, source="screen survey"
    )
