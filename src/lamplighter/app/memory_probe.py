"""`lamplighter memory probe`: score the agent on a probe set, with memory off or on.

Each probe and attempt runs in a throwaway store of its own, made in a
new folder and removed when the attempt ends, so your own store is never
opened and nothing of a probe's store is kept but its result. With
memory on, the store starts with the set's seed items; with it off, with
none. The settings are the same in both arms, memory enabled in each, so
the two differ only by what the store holds.
"""

import contextlib
import dataclasses
import json
import os
import shutil
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TextIO

from lamplighter.app.chat import Stores, Tooling, check_schemas, listed, run_spec
from lamplighter.app.child_tools import ChildToolsMap
from lamplighter.app.config import Config, check_across
from lamplighter.app.model_set import ModelSet
from lamplighter.app.policy_settings import check_rules
from lamplighter.app.probe_set import ProbeSet
from lamplighter.app.read_child import read_only_child
from lamplighter.app.tool_folders import make_tool_folders
from lamplighter.app.trial_limits import trial_limits
from lamplighter.core import (
    COMPACTION,
    MODEL_REQUEST,
    MODEL_RESPONSE,
    PAUSED,
    PROBE_KINDS,
    Deps,
    Observers,
    Probe,
    ProbeKind,
    RunningSessions,
    held_to,
    probe_answer,
    probe_message,
    probe_passes,
    run_summary,
    run_turn,
    saved_cost,
)
from lamplighter.ports import (
    BlobStore,
    Clock,
    Event,
    Failure,
    IdSource,
    Inbound,
    JsonObject,
    JsonValue,
    MemoryStore,
    Sender,
    utc_text,
)

SESSION = "memory-probe"
CHANNEL = "probe"
# How much of each reply the results of a made-up set keep.
MOST_REPLY_CHARS = 300
_PRIVATE = 0o700

type Arm = Literal["on", "off"]


@dataclass(frozen=True)
class ProbeParts:
    """What a probe run is built from beside its request. A test gives its own.

    `open_store` opens the stores of one attempt in a folder, `tooling`
    builds an attempt's tools from its settings once its folders are made,
    which the attempt closes at its end, and `memory_at` gives the memory
    store kept in a folder, which reads the seed before any run starts.
    """

    clock: Clock
    ids: IdSource
    code_revision: str
    open_store: Callable[[Path, Config], Stores | Failure]
    tooling: Callable[[Config], Callable[[BlobStore], Tooling]]
    models: Callable[[Config], ModelSet]
    memory_at: Callable[[Path], MemoryStore]
    out: TextIO
    errors: TextIO


@dataclass(frozen=True)
class ProbeRequest:
    """One arm of a probe set: its settings, its attempts and its folders.

    `folder` is an empty folder the attempts' stores are made in, and
    `results` the folder the results file is written to. No attempt starts
    once those already run add up to `budget_micro_dollars`, None for no
    budget.
    """

    probe_set: ProbeSet
    config: Config
    arm: Arm
    attempts: int
    folder: Path
    results: Path
    budget_micro_dollars: int | None


@dataclass(frozen=True)
class ProbeResult:
    """How one attempt of one probe went.

    `reply` and `queries` are kept for a made-up set only, and are None
    for a set drawn from your own facts, so its results hold no fact of
    yours. `model` is the model the run asked last, or None when it asked
    none. `micro_dollars` is what the replies with a price cost, and
    `priced` says whether every reply had one, so a run of a model with no
    price still counts what the priced replies cost.
    """

    probe_id: str
    kind: ProbeKind
    attempt: int
    passed: bool
    run_reason: str | None
    recall_calls: int
    model: str | None
    micro_dollars: int
    priced: bool
    reply: str | None
    queries: tuple[str, ...] | None


async def run_probes(parts: ProbeParts, request: ProbeRequest) -> int:
    """Run every probe `attempts` times, write the results, and give the exit code.

    Gives 1 when the run did not start, or stopped before its end.
    """
    if not request.config.memory.enabled:
        parts.errors.write(
            "The probe set runs with memory enabled in both arms,"
            " and these settings have it off.\n"
        )
        return 1
    own = request.config.own.files
    if request.probe_set.made_up and own:
        parts.errors.write(
            "A made-up probe set keeps each reply in its results, so its settings"
            f" must read nothing from your own folder, and these read {len(own)}"
            f" files from {request.config.context.own_dir}. Use"
            " bench/memory/lamplighter.toml.\n"
        )
        return 1
    problem = await seed_problem(parts, request.probe_set.seed, request.folder)
    if problem is not None:
        parts.errors.write(problem + "\n")
        return 1
    stamp = parts.clock.now().strftime("%Y%m%dT%H%M%SZ")
    path = request.results / f"probe-{request.arm}-{stamp}.json"
    results: list[ProbeResult] = []
    for attempt in range(1, request.attempts + 1):
        for probe in request.probe_set.probes:
            spent = _spent(results)
            budget = request.budget_micro_dollars
            if budget is not None and spent >= budget:
                parts.errors.write(
                    f"Stopped: the runs so far cost {_dollars(spent)}, and the"
                    f" budget is {_dollars(budget)}.\n"
                )
                return _ended(parts, request, path, results, 1)
            result = await probe_attempt(parts, request, probe, attempt)
            if isinstance(result, Failure):
                parts.errors.write(result.message + "\n")
                return _ended(parts, request, path, results, 1)
            results.append(result)
            # Written after every attempt, so a run that stops keeps what it paid for.
            _write(path, _results_json(parts, request, results))
    return _ended(parts, request, path, results, 0)


def passes_line(arm: Arm, results: Sequence[ProbeResult]) -> str:
    """Give the report's line: the passes of each kind out of its attempts."""
    counts = [
        f"{kind} {sum(r.passed for r in results if r.kind == kind)}"
        f" of {sum(r.kind == kind for r in results)}"
        for kind in PROBE_KINDS
    ]
    # A reply with no price adds nothing, so the cost is then a least.
    least = "" if all(result.priced for result in results) else "at least "
    spent = _dollars(_spent(results))
    return f"Memory {arm}: " + ", ".join(counts) + f". Cost {least}{spent}."


async def seed_problem(parts: ProbeParts, seed: Path, folder: Path) -> str | None:
    """Give why the seed cannot be used, or None, before any money is spent."""
    # The seed is read through a copy, as an attempt's store will read it,
    # so a file the store would pass over is found before any money is spent.
    check = folder / "seed-check"
    check.mkdir(mode=_PRIVATE)
    _copy_seed(seed, check / "items")
    try:
        stored = await parts.memory_at(check).items()
    finally:
        shutil.rmtree(check)
    if isinstance(stored, Failure):
        return f"The seed could not be read: {stored.message}"
    if stored.skipped:
        return "The seed has files the store passes over:\n" + "\n".join(stored.skipped)
    kept_here = [item.id for item in stored.items if item.kept_here]
    if kept_here:
        return (
            f"The seed item {kept_here[0]} is kept on this Mac. A probe set's seed"
            " holds no such fact, since its runs go to the model in the settings."
        )
    return None


def _copy_seed(seed: Path, items: Path) -> None:
    items.mkdir(mode=_PRIVATE)
    for found in sorted(seed.iterdir()):
        if found.is_file():
            shutil.copyfile(found, items / found.name)


async def probe_attempt(
    parts: ProbeParts, request: ProbeRequest, probe: Probe, attempt: int
) -> ProbeResult | Failure:
    """Ask one probe once, in a store of its own made and removed here."""
    events = await asked_once(
        parts,
        request.config,
        request.folder / f"{probe.id}-{attempt}",
        probe_message(probe.question),
        seed=request.probe_set.seed if request.arm == "on" else None,
    )
    if isinstance(events, Failure):
        return events
    return _result(request, probe, attempt, events)


async def asked_once(
    parts: ProbeParts, config: Config, folder: Path, text: str, seed: Path | None = None
) -> Sequence[Event] | Failure:
    """Run one message in a store of its own, and give what the run saved.

    The store is made in `folder`, which is made and removed here too, with
    the facts of `seed` in its memory. A cancel removes them as well.
    """
    folder.mkdir(mode=_PRIVATE)
    try:
        own = _attempt_config(config, folder)
        store = Path(own.store.dir)
        store.mkdir(mode=_PRIVATE)
        if seed is not None:
            (store / "memory").mkdir(mode=_PRIVATE)
            _copy_seed(seed, store / "memory" / "items")
        problem = make_tool_folders(own.tools)
        if problem is not None:
            # The folders are resolved already, so none is reached by a link.
            raise ValueError(problem)
        stores = parts.open_store(store, own)
        if isinstance(stores, Failure):
            return stores
        try:
            # One process runs every attempt, so each attempt's tools are
            # closed as it ends, a refused rule included.
            with contextlib.closing(parts.tooling(own)(stores.blobs)) as tooling:
                return await _session(parts, own, stores, tooling, folder.name, text)
        finally:
            stores.close()
    finally:
        shutil.rmtree(folder)


def _attempt_config(config: Config, folder: Path) -> Config:
    # Resolved, since the wall names real paths, and a temporary folder on
    # a Mac is reached through a link.
    real = Path(os.path.realpath(folder))
    tools = dataclasses.replace(
        config.tools,
        work_dir=str(real / "work"),
        scratch_dir=str(real / "scratch"),
    )
    store = dataclasses.replace(config.store, dir=str(real / "store"))
    # The settings' rules for folders hold for the attempt's folders too.
    check_across(
        store,
        tools,
        config.context,
        config.checks,
        (config.settings_dir, config.checkout, config.bench_dir),
    )
    return dataclasses.replace(config, store=store, tools=tools)


async def _session(
    parts: ProbeParts,
    config: Config,
    stores: Stores,
    tooling: Tooling,
    message_id: str,
    text: str,
) -> Sequence[Event] | Failure:
    check_schemas(tooling.tools)
    check_rules(config.policy.rules, listed(tooling.tools, config))
    models = parts.models(config)
    try:
        # A trial's kind, since no person is there to answer a question:
        # code answers it as the bench does.
        chat_spec = run_spec(config, tooling, parts.code_revision, kept_here=False)
        limited = held_to(chat_spec, trial_limits(config))
        spec = dataclasses.replace(limited, kind="trial")
        at = utc_text(parts.clock.now())
        accepted = await stores.inbox.accept(
            Inbound(
                channel=CHANNEL,
                native_id=message_id,
                conversation=SESSION,
                sender=Sender(id=CHANNEL, verified=True),
                kind="message",
                text=text,
                sent_at=at,
                received_at=at,
            )
        )
        if isinstance(accepted, Failure):
            return accepted
        ended = await run_turn(
            SESSION, spec, probe_deps(parts, models, tooling, stores)
        )
        if isinstance(ended, PAUSED):
            raise ValueError("a probe never waits: code answers each question")
        if isinstance(ended, Failure):
            return ended
        return await stores.log.read(SESSION, 0)
    finally:
        await models.close()


def _result(
    request: ProbeRequest, probe: Probe, attempt: int, events: Sequence[Event]
) -> ProbeResult:
    summary = run_summary(events)
    answer = probe_answer(events)
    kept = request.probe_set.made_up
    costs = [
        saved_cost(event.payload)
        for event in events
        if event.type in (MODEL_RESPONSE, COMPACTION)
    ]
    return ProbeResult(
        probe_id=probe.id,
        kind=probe.kind,
        attempt=attempt,
        passed=probe_passes(probe, answer.reply),
        run_reason=None if summary is None else summary.reason,
        recall_calls=answer.recall_calls,
        model=_model_asked(events),
        micro_dollars=sum(cost or 0 for cost in costs),
        priced=None not in costs,
        reply=answer.reply[:MOST_REPLY_CHARS] if kept else None,
        queries=answer.queries if kept else None,
    )


def _model_asked(events: Sequence[Event]) -> str | None:
    asked = [event for event in events if event.type == MODEL_REQUEST]
    model = asked[-1].payload.get("model") if asked else None
    return model if isinstance(model, str) else None


def probe_deps(
    parts: ProbeParts, models: ModelSet, tooling: Tooling, stores: Stores
) -> Deps:
    """Give what a run in a throwaway store needs: its stores, its tools, `models`."""
    return Deps(
        log=stores.log,
        inbox=stores.inbox,
        outbox=stores.outbox,
        models=models.clients,
        health=models.health,
        tools=tooling.tools,
        ledger=stores.ledger,
        blobs=stores.blobs,
        memory=stores.memory,
        clock=parts.clock,
        ids=parts.ids,
        observers=Observers(),
        running=RunningSessions(),
        looks_secret=stores.looks_secret,
        child_tools=ChildToolsMap(read_only_child(tooling.tools)),
    )


def _ended(
    parts: ProbeParts,
    request: ProbeRequest,
    path: Path,
    results: Sequence[ProbeResult],
    code: int,
) -> int:
    _write(path, _results_json(parts, request, results))
    parts.out.write(passes_line(request.arm, results) + "\n")
    parts.out.write(f"Results: {path}\n")
    return code


def _results_json(
    parts: ProbeParts, request: ProbeRequest, results: Sequence[ProbeResult]
) -> JsonObject:
    return {
        "v": 1,
        "arm": request.arm,
        "attempts": request.attempts,
        "made_up": request.probe_set.made_up,
        "code_revision": parts.code_revision,
        "passes": {
            kind: {
                "passed": sum(r.passed for r in results if r.kind == kind),
                "of": sum(r.kind == kind for r in results),
            }
            for kind in PROBE_KINDS
        },
        "micro_dollars": _spent(results),
        "priced": all(result.priced for result in results),
        "results": [_result_json(result) for result in results],
    }


def _result_json(result: ProbeResult) -> JsonObject:
    shown: dict[str, JsonValue] = {
        "id": result.probe_id,
        "kind": result.kind,
        "attempt": result.attempt,
        "pass": result.passed,
        "run_reason": result.run_reason,
        "recall_calls": result.recall_calls,
        "micro_dollars": result.micro_dollars,
        "priced": result.priced,
    }
    if result.reply is not None and result.queries is not None:
        shown["reply"] = result.reply
        shown["queries"] = list(result.queries)
    return shown


def _write(path: Path, results: JsonObject) -> None:
    # Through a file renamed over the last, so a reader finds a whole file.
    temporary = path.with_suffix(".json.new")
    temporary.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _spent(results: Sequence[ProbeResult]) -> int:
    return sum(result.micro_dollars for result in results)


def _dollars(micro_dollars: int) -> str:
    return f"${micro_dollars / 1_000_000:.2f}"
