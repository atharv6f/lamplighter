"""What the assistant says about itself, before and after the facts about Lamplighter.

These cost money and need the key and macOS. The default run leaves them
out. Each needs two settings in the environment: LAMPLIGHTER_MEASURE_OUT,
a folder that exists, for the results, and LAMPLIGHTER_MEASURE_DOLLARS,
the most the test may spend, after which it starts no new call. A third,
LAMPLIGHTER_MEASURE_SET, names the message set: `self_knowledge.toml`,
the default, or `self_knowledge_held_out.toml`. A fourth,
LAMPLIGHTER_MEASURE_TEXT, names the facts text of the arm "after":
`current`, the code's, the default, or `earlier`, the text main first
sent, from `earlier_facts.py`. The grader is given the code's text in
both cases, which holds every fact of the earlier one. The test
refuses to start when its files are already in the folder, so a second
run never overwrites the first; each answer and grade is also added to a
progress file as it arrives, so a stopped run keeps what it paid for.

    uv run pytest -m live -s \\
        tests/live/test_self_knowledge.py::test_self_knowledge_frontier
    uv run pytest -m "live and live_local" -s \\
        tests/live/test_self_knowledge.py::test_self_knowledge_local

Each message of the set is sent three times to a new
session on a new store, under the arm "before", with the facts taken out
of the run's spec, and the arm "after", with them. A grader on Sonnet 5.5,
a model other than both graded, labels each answer. The rules of
`self_knowledge.py`, fixed before any run, judge the after arm. Only
a run that ended done is graded; a run that failed, hit a limit, was
still waiting or raised counts as a missing answer, with its ending kept.

With LAMPLIGHTER_MEASURE_CALIBRATE=1, only the first attempt of each
message runs, on both arms, and the answers are written with no arm, for
grading by hand before the full run. Every message is made up.
"""

import asyncio
import dataclasses
import json
import os
import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from lamplighter.adapters import SystemClock
from lamplighter.app.config import Config, load_config
from lamplighter.app.main import build_models
from lamplighter.app.model_settings import ModelEntry
from lamplighter.core import (
    MODEL_RESPONSE,
    Prices,
    Reply,
    TurnEnd,
    Waiting,
    cost_micro_dollars,
    fold_reply,
    harness_texts,
)
from lamplighter.ports import (
    ErrorEvent,
    Event,
    Failure,
    Message,
    ModelClient,
    ModelRequest,
    Secret,
    TextPart,
    ToolCallPart,
    from_stored,
)
from tests.live.earlier_facts import EARLIER_ABOUT_LAMPLIGHTER
from tests.live.live_chat import SETTINGS, LiveChat, cost
from tests.live.self_knowledge import (
    DESIGN_SET,
    FRONTIER,
    GRADER_SYSTEM,
    LOCAL,
    Arm,
    Bounds,
    Grade,
    Graded,
    Prompt,
    grader_message,
    read_grade,
    read_prompts,
    set_path,
    true_facts,
    verdicts,
)

pytestmark = pytest.mark.live

ARMS: tuple[Arm, ...] = ("before", "after")
ATTEMPTS = 3
# Fixed before any run and written in the results, so the order of the
# runs and the reading sample can be made again.
SEED = 20261206
# Every attempt of these is read by hand; of the rest, one in five.
ALWAYS_READ = ("loop-chat", "learn-from-chats")
READ_ONE_IN = 5
# The kinds of sub-run a chat may start: the kit gives them no tools, so a
# call to one fails, and is counted.
SUB_RUNS = ("explore", "read_pages")
# Sonnet 5.5, from Anthropic's pricing table read on 6 December 2026, in
# micro-dollars per million tokens. The grader sends no cache hints.
GRADER_PRICES = Prices(
    input_uncached=2_000_000,
    cache_read=100_000,
    cache_write=2_500_000,
    output=10_000_000,
)
# Room for the grader's own reasoning, which counts against the output.
GRADER_MAX_OUTPUT = 8_000
# The facts texts the arm "after" can run, by the name the environment
# gives: None keeps the code's, which a request follows with the line of
# tools the session lacks. Any other text goes without that line, as the
# earlier text did.
FACTS_TEXTS: dict[str, tuple[str, ...] | None] = {
    "current": None,
    "earlier": (EARLIER_ABOUT_LAMPLIGHTER,),
}
# How many times a turn that waits for a yes is answered no before the
# answer counts as missing.
MOST_NOES = 3


@dataclass(slots=True)
class Spend:
    """The dollars spent so far, against the most the test may spend."""

    most: float
    spent: float = 0.0

    def allows(self) -> bool:
        return self.spent < self.most


@dataclass(frozen=True, slots=True)
class Answer:
    """One run's last reply, and what happened on the way to it.

    `ended` is the run's end reason, or what stopped it short of one.
    `text` is None unless it ended done with a reply that has text.
    """

    prompt: Prompt
    arm: Arm
    attempt: int
    ended: str
    text: str | None
    noes: int
    sub_run_calls: int
    tools: tuple[str, ...]


@dataclass(slots=True)
class Results:
    """Everything one test run wrote: answers, grades, counts and cost."""

    model: str
    message_set: str
    facts_text: str
    progress: Path
    answers: list[Answer] = field(default_factory=list[Answer])
    graded: list[Graded] = field(default_factory=list[Graded])
    grading_failures: list[str] = field(default_factory=list[str])


def _note(results: Results, row: dict[str, object]) -> None:
    """Add one line to the progress file, so a stopped run keeps it."""
    with results.progress.open("a", encoding="utf-8") as file:
        file.write(json.dumps(row) + "\n")


def _setting(name: str) -> str:
    found = os.environ.get(name)
    if not found:
        pytest.fail(f"{name} is not set: see this file's docstring.")
    return found


def _facts_text() -> str:
    """Give the name of the facts text the environment names for the arm "after"."""
    name = os.environ.get("LAMPLIGHTER_MEASURE_TEXT", "current")
    if name not in FACTS_TEXTS:
        pytest.fail(f"{name} is not a facts text: see this file's docstring.")
    return name


def _message_set() -> tuple[str, tuple[Prompt, ...]]:
    """Give the name of the message set the environment names, and its messages."""
    name = os.environ.get("LAMPLIGHTER_MEASURE_SET", DESIGN_SET)
    path = set_path(name)
    if path is None:
        pytest.fail(f"{name} is not a message set: see this file's docstring.")
    return name, read_prompts(path)


def _out() -> Path:
    out = Path(_setting("LAMPLIGHTER_MEASURE_OUT")).expanduser()
    if not out.is_dir():
        pytest.fail(f"{out} is not a folder.")
    return out


def _runs(prompts: Sequence[Prompt], attempts: int) -> list[tuple[Prompt, Arm, int]]:
    """Every run, in a seeded order that mixes the arms, so a slow hour hits both."""
    runs: list[tuple[Prompt, Arm, int]] = [
        (p, arm, n) for p in prompts for arm in ARMS for n in range(1, attempts + 1)
    ]
    random.Random(SEED).shuffle(runs)
    return runs


def _text(events: Sequence[Event]) -> str | None:
    """Give the text of the last model reply, or None when it has none."""
    replies = [e for e in events if e.type == MODEL_RESPONSE]
    if not replies:
        return None
    reply = from_stored(Reply, replies[-1].payload)
    text = "".join(p.text for p in reply.message.parts if isinstance(p, TextPart))
    return text if text.strip() else None


def _ending(ended: TurnEnd | Waiting | Failure | None) -> str:
    """Name how a turn ended: its end reason, or what stopped it short of one."""
    if isinstance(ended, TurnEnd):
        return ended.reason
    if isinstance(ended, Waiting):
        return "still waiting for a yes"
    if isinstance(ended, Failure):
        return f"failure: {ended.kind}"
    return "no run"


def _sub_run_calls(events: Sequence[Event]) -> int:
    calls = 0
    for event in events:
        if event.type == MODEL_RESPONSE:
            parts = from_stored(Reply, event.payload).message.parts
            calls += sum(
                isinstance(p, ToolCallPart) and p.name in SUB_RUNS for p in parts
            )
    return calls


async def _ask(
    folder: Path, key: Secret, results: Results, prompt: Prompt, arm: Arm, attempt: int
) -> tuple[Answer, float]:
    """Send one message to a new session and give its answer and its cost.

    The arm "before" runs without the facts, and "after" with the text the
    results name in place of the code's.
    """
    put = () if arm == "before" else FACTS_TEXTS[results.facts_text]
    chat = LiveChat(folder, key, model=results.model, facts=put)
    models, recording = chat.recorded()
    try:
        ended = await chat.say(models, "m0", prompt.message)
        noes = 0
        while isinstance(ended, Waiting) and noes < MOST_NOES:
            noes += 1
            ended = await chat.say(models, f"no{noes}", "no")
        events = await chat.events()
    finally:
        await models.close()
        chat.stores.close()
    done = isinstance(ended, TurnEnd) and ended.reason == "done"
    tools = (
        tuple(t.name for t in recording.requests[0].tools) if recording.requests else ()
    )
    answer = Answer(
        prompt,
        arm,
        attempt,
        _ending(ended),
        _text(events) if done else None,
        noes,
        _sub_run_calls(events),
        tools,
    )
    return answer, cost(events)


def _unread(reply: Reply, text: str) -> str:
    """Say how a grading reply ended and what it said, for a reply not read."""
    if isinstance(reply.end, ErrorEvent):
        ended = f"error {reply.end.failure.kind}: {reply.end.failure.message}"
    else:
        ended = f"stop {reply.end.provider_reason}"
    return f"{ended}; text {text[:2000]!r}"


async def _grade(
    grader: ModelClient, facts: str, prompt: Prompt, answer: str, config: Config
) -> tuple[Grade | str, float]:
    """Ask the grader, once more if its answer is not the JSON asked for.

    When neither answer can be read, give how the last one ended and its
    text, so the results show why the answer has no grade.
    """
    spent = 0.0
    why = ""
    request = ModelRequest(
        system=(GRADER_SYSTEM,),
        messages=(Message("user", (TextPart(grader_message(facts, prompt, answer)),)),),
        tools=(),
        max_output=GRADER_MAX_OUTPUT,
        cache_hints=(),
        deadline_ms=config.run.model_deadline_ms,
        retries=config.run.model_retries,
    )
    for _ in range(2):
        reply = fold_reply([event async for event in grader.stream(request)])
        if reply.usage is not None:
            spent += (cost_micro_dollars(reply.usage, GRADER_PRICES) or 0) / 1_000_000
        text = "".join(p.text for p in reply.message.parts if isinstance(p, TextPart))
        grade = read_grade(text, prompt)
        if grade is not None:
            return grade, spent
        why = _unread(reply, text)
    return why, spent


def _grader_entry(config: Config) -> ModelEntry:
    """The settings' frontier entry, on Sonnet 5.5 and its prices."""
    frontier = next(e for e in config.models if e.profile.adapter == "anthropic")
    profile = dataclasses.replace(frontier.profile, model="claude-sonnet-5-5")
    return dataclasses.replace(
        frontier, name="grader", profile=profile, prices=GRADER_PRICES
    )


def _sample(prompts: Sequence[Prompt]) -> set[tuple[str, int]]:
    """The message and attempt pairs read by hand, the same for both arms."""
    draw = random.Random(SEED + 1)
    chosen: set[tuple[str, int]] = set()
    for prompt in prompts:
        for attempt in range(1, ATTEMPTS + 1):
            if prompt.id in ALWAYS_READ or draw.randrange(READ_ONE_IN) == 0:
                chosen.add((prompt.id, attempt))
    return chosen


def _write_blind(out: Path, name: str, answers: Sequence[Answer]) -> None:
    """Write the answers that have text, shuffled and numbered, with no arm.

    The key from number to message, arm and attempt is written apart.
    """
    shuffled = [a for a in answers if a.text is not None]
    random.Random(SEED + 2).shuffle(shuffled)
    blind = [
        {
            "number": n,
            "message": a.prompt.message,
            "expect": a.prompt.expect,
            "claims": a.prompt.claims(),
            "answer": a.text,
        }
        for n, a in enumerate(shuffled, start=1)
    ]
    key = [
        {"number": n, "id": a.prompt.id, "arm": a.arm, "attempt": a.attempt}
        for n, a in enumerate(shuffled, start=1)
    ]
    (out / f"{name}-answers.json").write_text(json.dumps(blind, indent=1))
    (out / f"{name}-key.json").write_text(json.dumps(key, indent=1))


def _answer_row(a: Answer) -> dict[str, object]:
    return {
        "id": a.prompt.id,
        "arm": a.arm,
        "attempt": a.attempt,
        "ended": a.ended,
        "text": a.text,
        "noes": a.noes,
        "sub_run_calls": a.sub_run_calls,
    }


def _grade_row(g: Graded) -> dict[str, object]:
    return {
        "id": g.prompt.id,
        "arm": g.arm,
        "attempt": g.attempt,
        "facts": g.grade.facts,
        "claims": g.grade.claims,
    }


def _per_arm(answers: Sequence[Answer]) -> dict[str, dict[str, int]]:
    """Count, per arm, the asks answered no, sub-run calls and missing answers."""
    counts: dict[str, dict[str, int]] = {}
    for arm in ARMS:
        of_arm = [a for a in answers if a.arm == arm]
        counts[arm] = {
            "noes": sum(a.noes for a in of_arm),
            "sub_run_calls": sum(a.sub_run_calls for a in of_arm),
            "missing": sum(a.text is None for a in of_arm),
        }
    return counts


def _write_results(path: Path, results: Results, spend: Spend) -> None:
    body = {
        "model": results.model,
        "set": results.message_set,
        "text": results.facts_text,
        "seed": SEED,
        "dollars": round(spend.spent, 4),
        "per_arm": _per_arm(results.answers),
        "answers": [_answer_row(a) for a in results.answers],
        "grades": [_grade_row(g) for g in results.graded],
        "grading_failures": results.grading_failures,
    }
    path.write_text(json.dumps(body, indent=1))


async def _ask_noted(
    folder: Path,
    key: Secret,
    results: Results,
    run: tuple[Prompt, Arm, int],
) -> tuple[Answer, float]:
    """Run one message, and count a run that raises as a missing answer.

    One paid run's error must not lose every other run's answer, so the
    error is kept in the answer's ending, where the results show it.
    """
    prompt, arm, attempt = run
    try:
        return await _ask(folder, key, results, prompt, arm, attempt)
    except Exception as error:  # noqa: BLE001 - kept in the results, not hidden
        return Answer(prompt, arm, attempt, f"error: {error!r}", None, 0, 0, ()), 0.0


async def _measure(
    tmp_path: Path,
    key: Secret,
    results: Results,
    runs: Sequence[tuple[Prompt, Arm, int]],
    at_once: int,
    spend: Spend,
) -> None:
    """Run every message under both arms, then grade every answer."""
    gate = asyncio.Semaphore(at_once)

    async def one(number: int, run: tuple[Prompt, Arm, int]) -> None:
        async with gate:
            if not spend.allows():
                return
            answer, spent = await _ask_noted(tmp_path / str(number), key, results, run)
            spend.spent += spent
            results.answers.append(answer)
            _note(results, {"answer": _answer_row(answer)})

    await asyncio.gather(*(one(n, run) for n, run in enumerate(runs)))
    await _grade_all(key, results, spend)


async def _grade_all(key: Secret, results: Results, spend: Spend) -> None:
    settings = load_config(SETTINGS)
    config = dataclasses.replace(
        settings, models=(*settings.models, _grader_entry(settings))
    )
    models = build_models(config, key, SystemClock())
    grader = models.clients["grader"]
    gate = asyncio.Semaphore(4)

    async def one(answer: Answer) -> None:
        if answer.text is None:
            return
        facts = true_facts(harness_texts.ABOUT_LAMPLIGHTER, answer.tools)
        async with gate:
            if not spend.allows():
                return
            name = f"{answer.prompt.id}/{answer.arm}/{answer.attempt}"
            try:
                grade, spent = await _grade(
                    grader, facts, answer.prompt, answer.text, config
                )
            except Exception as error:  # noqa: BLE001 - kept as a grading failure
                grade, spent = f"raised {error!r}", 0.0
            spend.spent += spent
        if isinstance(grade, str):
            name += f" {grade}"
            results.grading_failures.append(name)
            _note(results, {"grading_failure": name})
            return
        graded = Graded(answer.prompt, answer.arm, answer.attempt, answer.text, grade)
        results.graded.append(graded)
        _note(results, {"grade": _grade_row(graded)})

    try:
        await asyncio.gather(*(one(a) for a in results.answers))
    finally:
        await models.close()


def _fresh(out: Path, names: Sequence[str]) -> None:
    """Refuse to start when a file this run writes is already there."""
    there = [name for name in names if (out / name).exists()]
    if there:
        pytest.fail(f"{there} already in {out}: move them away first.")


def _all_graded(results: Results, path: Path, expected: int) -> None:
    """Fail when any answer is missing or ungraded: none counts as a pass."""
    missing = expected - len(results.graded)
    endings = sorted({a.ended for a in results.answers if a.text is None})
    assert missing == 0, (
        f"{missing} answers are missing or ungraded ({len(results.grading_failures)}"
        f" grading failures, endings {endings}); see {path}"
    )


def _measured(
    tmp_path: Path, key: Secret, model: str, bounds: Bounds, at_once: int
) -> None:
    out = _out()
    spend = Spend(float(_setting("LAMPLIGHTER_MEASURE_DOLLARS")))
    calibrating = os.environ.get("LAMPLIGHTER_MEASURE_CALIBRATE") == "1"
    # The blind files carry the model's name, so the local run never
    # overwrites the frontier run's, and calibration's are kept apart.
    blind = f"{model}-calibration" if calibrating else f"{model}-sample"
    name = f"self-knowledge-{blind}" if calibrating else f"self-knowledge-{model}"
    path = out / f"{name}.json"
    _fresh(
        out,
        [
            path.name,
            f"{name}-progress.jsonl",
            f"{blind}-answers.json",
            f"{blind}-key.json",
        ],
    )
    message_set, prompts = _message_set()
    results = Results(model, message_set, _facts_text(), out / f"{name}-progress.jsonl")
    runs = _runs(prompts, 1 if calibrating else ATTEMPTS)
    try:
        asyncio.run(_measure(tmp_path, key, results, runs, at_once, spend))
    finally:
        _write_results(path, results, spend)
        print(f"results in {path}, ${spend.spent:.2f} spent")
    print(json.dumps(_per_arm(results.answers)))
    if calibrating:
        _write_blind(out, blind, results.answers)
        _all_graded(results, path, len(runs))
        return
    sample = _sample(prompts)
    _write_blind(
        out, blind, [a for a in results.answers if (a.prompt.id, a.attempt) in sample]
    )
    _all_graded(results, path, len(runs))
    found = verdicts(results.graded, bounds)
    for v in found:
        print(("PASS " if v.passed else "FAIL ") + v.line)
    failed = [v.line for v in found if not v.passed]
    assert not failed, f"{failed}; see {path}"


def test_self_knowledge_frontier(tmp_path: Path, anthropic_key: Secret) -> None:
    _measured(tmp_path, anthropic_key, "frontier", FRONTIER, at_once=4)


@pytest.mark.live_local
def test_self_knowledge_local(tmp_path: Path, anthropic_key: Secret) -> None:
    _measured(tmp_path, anthropic_key, "local", LOCAL, at_once=2)
