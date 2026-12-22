"""One trial of the bench: one run of the agent on a task, its commands in a container.

It knows nothing of Harbor. It is given the instruction, the way into the
task's container, and folders, and it leaves a trial record. Each part that
goes wrong gives its failure as a value, and the trial goes straight to its
record, which then says the trial did not test the agent. Nothing is
caught: an exception is a bug, and leaves no record.
"""

import asyncio
import contextlib
import dataclasses
import os
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters.browser import BrowserSettings
from lamplighter.adapters.builtin_tools import LoadableSkill, ToolSettings
from lamplighter.adapters.coding_tools import TrialWalls
from lamplighter.adapters.container import AsRoot, ContainerExecutor
from lamplighter.app.bench_coding import coding_trial, task_session_of, trial_rules
from lamplighter.app.bench_connectors import (
    BenchFakes,
    TrialLinks,
    state_path,
    trial_servers,
)
from lamplighter.app.bench_review import review_trial, trial_pull
from lamplighter.app.box_copy import copy_into_box
from lamplighter.app.box_log import copy_log_into_box
from lamplighter.app.chat import (
    Connectors,
    Stores,
    Tooling,
    check_schemas,
    fitted_spec,
    listed,
    run_spec,
)
from lamplighter.app.child_tools import ChildToolsMap, OpenChild
from lamplighter.app.children import session_children
from lamplighter.app.config import Config, load_config, read_place
from lamplighter.app.config_record import config_from_record, record_of
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.app.model_set import ModelSet
from lamplighter.app.policy_settings import check_rules
from lamplighter.app.visible_results import VisibleResults
from lamplighter.app.work_bounds import out_of_bounds
from lamplighter.bench import (
    NO_SCREEN,
    OUTPUT_FAULT,
    BoundWord,
    InfraReason,
    ReviewSession,
    ScreenCounts,
    TaskSession,
    Tokens,
    TrialEnds,
    TrialRecord,
    infra_reason,
    read_record,
    record_text,
)
from lamplighter.core import (
    SCREEN_RESULT,
    Deps,
    Holding,
    Observers,
    RunningSessions,
    RunSpec,
    RunSummary,
    TurnEnd,
    Waiting,
    granted_sets,
    prepared_row,
    run_summary,
    run_turn,
)
from lamplighter.ports import (
    BlobStore,
    Clock,
    ConnectorServer,
    Event,
    EventLog,
    Executor,
    Failure,
    IdSource,
    Inbound,
    Sender,
    ToolProvider,
    utc_text,
)

SESSION = "bench-trial"
CHANNEL = "bench"
RECORD = "trial_record.json"


@dataclass(frozen=True)
class TrialRequest:
    """What one trial is given.

    `trial_folder` holds the box, which the container sees at the same path,
    and `harness/`, which no container sees. `config` is a stored config's
    file, or None when `settings` holds the config; with one, `settings`
    says only where the trial runs. The job folder is the folder
    above it. A trial starts only when what the job folder may have cost by
    its end, as `committed` says, is within `budget_micro_dollars`. The two
    planned values are what the run set was planned with, and a trial on
    anything else does not count. `task_folder` is the task's own folder: a `connectors`
    folder in it holds the made-up data of each service the task uses, and
    a `pages` folder the made-up pages the trial's reader reads.
    """

    instruction: str
    as_root: AsRoot
    user: tuple[int, int]
    trial_folder: Path
    settings: Path
    config: Path | None
    shell_path: str
    budget_micro_dollars: int
    planned_portable_id: str
    planned_revision: str
    task_folder: Path


@dataclass(frozen=True)
class TrialStore:
    """The stores of one trial, how to export its session, and how to close them.

    `export` writes the session into a new folder and gives the number of
    events it wrote.
    """

    stores: Stores
    export: Callable[[str, Path], Awaitable[int | Failure]]


@dataclass(frozen=True)
class TrialParts:
    """What a trial is built from beside its request. A test gives its own.

    `code_revision` is the code this process loaded, worked out once.
    `tools` builds the trial's tools behind the wall it is given, and the
    trial closes them at its end. `protected` are the bench's own paths no
    change in a trial may touch: its ledger file and its run sets folder.
    `fakes` are the bench's made-up connector servers, and `links` reaches
    the servers of a trial, each run from its own folder under the path it
    is given. `reader` gives the builder of a reader's tools for the
    browser of the trial's config, a folder of pages, which is all it
    reaches, and the file its requests are logged to. `python` is the
    Python of the task's image, which lists and copies the work folder for
    a coding task's tests. Those tests run in a folder of their own in
    `test_runs`, inside the container, as `tests_user`.
    """

    clock: Clock
    ids: IdSource
    code_revision: str
    open_store: Callable[[Path, Config], TrialStore | Failure]
    executor: Callable[[AsRoot, tuple[int, int], Path], ContainerExecutor]
    tools: Callable[
        [ToolSettings, BlobStore, Executor, tuple[LoadableSkill, ...]], Tooling
    ]
    models: Callable[[Config], ModelSet]
    protected: tuple[str, ...]
    reader: Callable[[BrowserSettings, Path, Path], OpenChild]
    fakes: BenchFakes
    links: Callable[[tuple[ConnectorServer, ...], Path], TrialLinks]
    python: str
    test_runs: str
    tests_user: tuple[int, int]


@dataclass(frozen=True)
class _Built:
    # `opening` is the message the harness puts after the instruction, as
    # a review's start puts its first message after yours.
    store: TrialStore
    executor: ContainerExecutor
    tooling: Tooling
    models: ModelSet
    opening: str | None


async def run_trial(parts: TrialParts, request: TrialRequest) -> TrialRecord:
    """Run one trial, write its record last, and give the record.

    The trial's config is read with its own checks, as `trial_config`
    says, and then its work folder, scratch folder and command path are
    those of the trial.
    """
    began = parts.clock.monotonic()
    config = trial_config(request)
    harness = request.trial_folder / "harness"
    harness.mkdir()
    at_most = committed(request.trial_folder.parent, config.run.max_micro_dollars)
    if at_most > request.budget_micro_dollars:
        return _written(harness, _stopped(parts, config, None, "budget_reached", began))
    store = parts.open_store(harness / "store", config)
    if isinstance(store, Failure):
        # The store's own words, so that a person can see why no run began.
        stopped = _stopped(parts, config, None, "harness_failure", began)
        return _written(harness, dataclasses.replace(stopped, run_detail=store.message))
    try:
        built = _build(parts, request, config, store)
        try:
            record = await _with_built(parts, request, config, built, began)
        finally:
            # Harbor runs every trial of a job in one process, so a handle
            # left open here would be left once for each trial.
            built.tooling.close()
            await built.models.close()
    finally:
        store.stores.close()
    return _written(harness, record)


def trial_config(request: TrialRequest) -> Config:
    """Read the trial's config, with the trial's folders and command path in it.

    A stored config's texts are those of its record, held in memory, so
    nothing of it is written into the work folder. Raises ValueError as
    `load_config` or `config_from_record` does, and OSError when a file
    cannot be read.
    """
    config = (
        load_config(request.settings)
        if request.config is None
        else config_from_record(
            record_of(request.config.read_bytes()), read_place(request.settings)
        )
    )
    box = request.trial_folder / "box"
    tools = dataclasses.replace(
        config.tools,
        work_dir=os.path.realpath(box / "work"),
        scratch_dir=os.path.realpath(box / "scratch"),
        shell_path=request.shell_path,
    )
    return dataclasses.replace(config, tools=tools)


def committed(job_folder: Path, run_limit: int) -> int:
    """Add what the finished trials spent to the run limit of each unfinished one.

    Trials run side by side, and one that has started is not stopped by the
    others' costs. So each trial with no record yet, the asking one too, is
    counted at its run's limit, or trials that start together would each see
    money left that the others are about to spend. A trial cut off before
    its record stays counted at its limit, as nobody knows what it spent. A
    run stops only after the reply that reaches its limit, so it can cost
    a little more than is counted here.
    """
    unfinished = sum(
        not (harness / RECORD).exists() for harness in job_folder.glob("*/harness")
    )
    return spent(job_folder) + unfinished * run_limit


def spent(job_folder: Path) -> int:
    """Add up the least that the trials already in a job folder spent.

    A record adds what its replies with a price cost, even when another of
    its replies had none, so one failed call does not hide a trial's spend.
    A record written before that was kept adds its cost, or nothing when the
    cost is not known. A record that cannot be read adds nothing.
    """
    total = 0
    for found in sorted(job_folder.glob(f"*/harness/{RECORD}")):
        record = read_record(found.read_text(encoding="utf-8", errors="replace"))
        if record is None:
            continue
        least = record.least_micro_dollars
        total += least if least is not None else record.micro_dollars or 0
    return total


def _build(
    parts: TrialParts, request: TrialRequest, config: Config, store: TrialStore
) -> _Built:
    work = Path(config.tools.work_dir)
    executor = parts.executor(request.as_root, request.user, work)
    tooling = parts.tools(
        config.tools, store.stores.blobs, executor, config.own.loadable()
    )
    with contextlib.ExitStack() as opened:
        # Leaving the block on an error closes the tools, as no caller has them.
        opened.callback(tooling.close)
        check_schemas(tooling.tools)
        check_rules(config.policy.rules, listed(tooling.tools, config))
        models = parts.models(config)
        opened.pop_all()
    return _Built(store, executor, tooling, models, None)


async def _with_built(
    parts: TrialParts,
    request: TrialRequest,
    config: Config,
    built: _Built,
    began: float,
) -> TrialRecord:
    harness = request.trial_folder / "harness"
    cap = config.tools.output_cap_chars
    servers = trial_servers(parts.fakes, request.task_folder, harness, cap)
    if isinstance(servers, str):
        stopped = _stopped(parts, config, None, "harness_failure", began)
        return dataclasses.replace(stopped, run_detail=servers)
    links = parts.links(servers, harness / "connectors" / "homes") if servers else None
    bare = built.tooling.tools
    built = dataclasses.replace(
        built, tooling=_with_servers(built.tooling, servers, links)
    )
    spec = _trial_spec(parts, config, built.tooling, harness)
    if not await built.executor.mark():
        return _stopped(parts, config, spec, "executor_unavailable", began)
    planned = (request.planned_portable_id, request.planned_revision)
    if (spec.portable_config_id, parts.code_revision) != planned:
        return _stopped(parts, config, spec, "config_mismatch", began)
    session = await _session(parts, request, config, built, spec, (bare, links))
    if isinstance(session, Failure) and built.executor.broken is not None:
        return _stopped(parts, config, spec, "executor_unavailable", began)
    if isinstance(session, Failure):
        session = session.message
    if isinstance(session, str):
        # A task whose session cannot be set up is the bench's fault, as a
        # made-up server that does not start is.
        stopped = _stopped(parts, config, spec, "harness_failure", began)
        return dataclasses.replace(stopped, run_detail=session)
    spec, built = session
    pages = request.task_folder / "pages"
    log = harness / "browser" / "requests.jsonl"
    reader = _reader(parts, config, pages, harness, log)
    ended = await _connected_run(parts, request, spec, built, links, reader)
    if isinstance(ended, str):
        # A made-up server that does not answer is the bench's fault, as a
        # container that does not start is.
        stopped = _stopped(parts, config, spec, "harness_failure", began)
        return dataclasses.replace(stopped, run_detail=ended)
    swept = await built.executor.sweep()
    events = await built.store.stores.log.read(SESSION, 0)
    summary = None if isinstance(events, Failure) else run_summary(events)
    sub_runs = await _sub_run_summaries(built.store.stores.log)
    screen = await _screen_of_trial(built.store.stores.log)
    ends = TrialEnds(
        run_reason=None if ended is None or summary is None else summary.reason,
        run_detail=_graded_detail(summary),
        command_unavailable=built.executor.broken is not None,
        swept=swept,
        exported=True,
    )
    # Measured after the sweep, so that nothing is still writing, and only
    # while the trial still counts.
    counts = infra_reason(ends) is None
    left = out_of_bounds(Path(config.tools.work_dir)) if counts else None
    # The check reads what each server kept, so it goes into the box after
    # the bounds, which are the agent's alone.
    copied = _copied_states(servers, harness, request) if counts else None
    # A task with pages is checked on its reader's requests, so they go
    # into the box of a trial that still counts and left nothing past a
    # bound: the sweep has then ended every process of the run, and the
    # bounds measured what the agent left alone. What the agent left in
    # the log's way is past a bound too.
    logged = (
        copy_log_into_box(log, request.trial_folder / "box")
        if pages.is_dir() and counts and left is None
        else None
    )
    if isinstance(logged, str):
        left = logged
    exported = await built.store.export(SESSION, harness / "export")
    # A copy this process cannot make fails the trial as an export that
    # does not land. One the agent's box refused is the agent's doing: the
    # trial counts, the check finds nothing, and the bounds name it.
    unwritten = next(
        (each for each in (copied, logged) if isinstance(each, Failure)), None
    )
    reason = infra_reason(
        dataclasses.replace(
            ends, exported=not isinstance(exported, Failure) and unwritten is None
        )
    )
    record = _record(
        parts,
        config,
        spec,
        summary,
        reason,
        _bound(left, copied) if reason is None else None,
        None if isinstance(exported, Failure) else exported,
        began,
        screen,
    )
    record = _with_sub_runs(record, sub_runs)
    if unwritten is None:
        return record
    return dataclasses.replace(record, run_detail=unwritten.message)


def _bound(
    left: BoundWord | None, copied: BoundWord | Failure | None
) -> BoundWord | None:
    # The bounds measured before the copies come first, with what the
    # agent left in the log's way: they say what the agent did. A box the
    # servers' copy could not write in is the next word. A copy this process
    # could not make has no word here: it fails the trial instead.
    if left is not None or isinstance(copied, Failure):
        return left
    return copied


def _trial_spec(
    parts: TrialParts, config: Config, tooling: Tooling, harness: Path
) -> RunSpec:
    # A set too large to load is left out, as a chat leaves it out.
    chat_spec, _ = fitted_spec(
        run_spec(config, tooling, parts.code_revision, private=False), tooling.tools
    )
    # The trial's own store is the store of this run.
    store = str(harness / "store")
    # The trial's box lies in the bench's folder, so the run is kept from
    # the bench's own files in it instead: the ledger and the run sets.
    kept = tuple(path for path in chat_spec.protected if path != config.bench_dir)
    # A trial's reader reads only the task's pages, so it is offered no site.
    return dataclasses.replace(
        chat_spec,
        kind="trial",
        protected=(*kept, *parts.protected, store),
        site_names=(),
    )


async def _session(
    parts: TrialParts,
    request: TrialRequest,
    config: Config,
    built: _Built,
    spec: RunSpec,
    servers: tuple[ToolProvider, TrialLinks | None],
) -> tuple[RunSpec, _Built] | Failure | str:
    # The run's spec and tools for the session the task names: a chat's
    # as they are, a coding session's on the trial's work folder, or a
    # review's of the task's pull request. `servers` holds the built-in
    # tools before the task's servers, and the servers' links. A task the
    # session cannot be set up for gives why, and a container that could
    # not list the folder gives its failure.
    session = task_session_of(request.task_folder)
    if isinstance(session, str):
        return session
    if session is None:
        return spec, built
    if isinstance(session, ReviewSession):
        return _review_session(request, built, spec, session, servers)
    return await _coding_session(parts, request, config, built, spec, session)


async def _coding_session(
    parts: TrialParts,
    request: TrialRequest,
    config: Config,
    built: _Built,
    spec: RunSpec,
    session: TaskSession,
) -> tuple[RunSpec, _Built] | Failure | str:
    if parts.tests_user[0] == request.user[0]:
        return "The tests' user is the agent's own, so its processes could reach them."
    rules = trial_rules(request.task_folder.name, session)
    walls = TrialWalls(
        agent=built.executor,
        root=parts.executor(request.as_root, (0, 0), Path("/")),
        tests=parts.executor(request.as_root, parts.tests_user, Path("/")),
        runs=parts.test_runs,
        tests_user=parts.tests_user,
    )
    coded = await coding_trial(
        spec,
        built.tooling.tools,
        walls,
        parts.python,
        config,
        rules,
        parts.clock,
        parts.ids,
    )
    if isinstance(coded, Failure):
        return coded
    tooling = dataclasses.replace(built.tooling, tools=coded.tools)
    return coded.spec, dataclasses.replace(built, tooling=tooling)


def _review_session(
    request: TrialRequest,
    built: _Built,
    spec: RunSpec,
    session: ReviewSession,
    servers: tuple[ToolProvider, TrialLinks | None],
) -> tuple[RunSpec, _Built] | str:
    # A review lists only its reads of the built-in tools, so those are
    # narrowed before the task's servers are joined to them again. What it
    # reads, the servers' answers too, shows its hidden characters, as in
    # a review's copy, and its children read through the same tools.
    pull = trial_pull(request.task_folder)
    if isinstance(pull, str):
        return pull
    bare, links = servers
    if links is None:
        raise ValueError("a review task's pull request is on its made-up GitHub")
    review = review_trial(spec, bare, session, pull)
    tools = VisibleResults(JoinedTools(review.tools, links.tools))
    tooling = dataclasses.replace(built.tooling, tools=tools)
    return review.spec, dataclasses.replace(
        built, tooling=tooling, opening=review.opening
    )


def _with_servers(
    tooling: Tooling, servers: tuple[ConnectorServer, ...], links: TrialLinks | None
) -> Tooling:
    if links is None:
        return tooling
    # The run is granted every row of the task's servers, as a chat is.
    return dataclasses.replace(
        tooling,
        tools=JoinedTools(tooling.tools, links.tools),
        connectors=Connectors(sets=granted_sets(servers)),
    )


async def _connected_run(
    parts: TrialParts,
    request: TrialRequest,
    spec: RunSpec,
    built: _Built,
    links: TrialLinks | None,
    reader: OpenChild | None,
) -> TurnEnd | str | None:
    # Each server's session is open, with its tools checked, before the run
    # starts, and every server's process has ended once it is over.
    if links is None:
        return await _one_run(parts, request, spec, built, reader)
    try:
        refused = await links.ready()
        if refused is not None:
            return refused
        return await _one_run(parts, request, spec, built, reader)
    finally:
        await links.close()


def _copied_states(
    servers: tuple[ConnectorServer, ...], harness: Path, request: TrialRequest
) -> BoundWord | Failure | None:
    if not servers:
        return None
    states = {
        f"{server.name}.json": state_path(harness, server.name) for server in servers
    }
    return copy_into_box(states, request.trial_folder / "box", ".connectors")


def _reader(
    parts: TrialParts, config: Config, pages: Path, harness: Path, log: Path
) -> OpenChild | None:
    # A task with no pages gives its reader an empty folder of the trial's
    # own, which no container but the guard sees.
    if config.browser is None:
        return None
    if not pages.is_dir():
        pages = harness / "no_pages"
        pages.mkdir()
    return parts.reader(config.browser, pages, log)


async def _one_run(
    parts: TrialParts,
    request: TrialRequest,
    spec: RunSpec,
    built: _Built,
    reader: OpenChild | None,
) -> TurnEnd | None:
    stores = built.store.stores
    at = utc_text(parts.clock.now())
    instruction = Inbound(
        channel=CHANNEL,
        native_id="instruction",
        conversation=SESSION,
        sender=Sender(id=CHANNEL, verified=True),
        kind="message",
        text=request.instruction,
        sent_at=at,
        received_at=at,
    )
    rows = (instruction,)
    if built.opening is not None:
        rows = (instruction, prepared_row(instruction, None, built.opening, at))
    for row in rows:
        if isinstance(await stores.inbox.accept(row), Failure):
            return None
    children = ChildToolsMap(session_children(built.tooling.tools, reader))
    deps = Deps(
        log=stores.log,
        inbox=stores.inbox,
        outbox=stores.outbox,
        models=built.models.clients,
        health=built.models.health,
        tools=built.tooling.tools,
        ledger=stores.ledger,
        blobs=stores.blobs,
        memory=stores.memory,
        clock=parts.clock,
        ids=parts.ids,
        observers=Observers(),
        running=RunningSessions(),
        looks_secret=stores.looks_secret,
        child_tools=children,
        screen=built.models.screen,
    )
    try:
        ended = await run_turn(SESSION, spec, deps)
    finally:
        # A run that ends on a failure while a child is open leaves its
        # tools held, and a reader's browser would run on in Harbor's
        # process, which runs the job's later trials too.
        await asyncio.shield(children.close_all())
    if isinstance(ended, (Waiting, Holding)):
        raise ValueError("a trial never waits: the bench answers each question")
    return None if ended is None or isinstance(ended, Failure) else ended


def _stopped(
    parts: TrialParts,
    config: Config,
    spec: RunSpec | None,
    reason: InfraReason,
    began: float,
) -> TrialRecord:
    return _record(parts, config, spec, None, reason, None, None, began, NO_SCREEN)


def _record(
    parts: TrialParts,
    config: Config,
    spec: RunSpec | None,
    summary: RunSummary | None,
    reason: InfraReason | None,
    left: BoundWord | None,
    exported_events: int | None,
    began: float,
    screen: ScreenCounts,
) -> TrialRecord:
    tokens = Tokens(0, 0, 0, 0)
    if summary is not None:
        counts = summary.tokens
        tokens = Tokens(counts.uncached, counts.read, counts.written, counts.output)
    return TrialRecord(
        portable_config_id=None if spec is None else spec.portable_config_id,
        config_id=None if spec is None else spec.config_id,
        code_revision=parts.code_revision,
        model=config.default_model().profile.model,
        provider=config.default_model().profile.adapter,
        session_id=SESSION,
        run_id=None if summary is None else summary.run_id,
        run_reason=None if summary is None else summary.reason,
        run_detail=_graded_detail(summary),
        models_called=() if summary is None else summary.models_called,
        escalated=False if summary is None else summary.escalated,
        skills_loaded=() if summary is None else summary.skills_loaded,
        gradable=reason is None,
        infra_reason=reason,
        left_out_of_bounds=left,
        steps=0 if summary is None else summary.steps,
        tool_calls=0 if summary is None else summary.tool_calls,
        tokens=tokens,
        micro_dollars=0 if summary is None else summary.micro_dollars,
        least_micro_dollars=0 if summary is None else summary.least_micro_dollars,
        ms=int((parts.clock.monotonic() - began) * 1000),
        exported_events=exported_events,
        screen=screen,
    )


def _with_sub_runs(
    record: TrialRecord, sub_runs: tuple[RunSummary, ...] | Failure
) -> TrialRecord:
    # The steps and tool calls stay the run's own: only what is billed adds up.
    if isinstance(sub_runs, Failure):
        return dataclasses.replace(record, micro_dollars=None)
    counts = [run.tokens for run in sub_runs]
    known = [run.micro_dollars for run in sub_runs if run.micro_dollars is not None]
    whole = record.micro_dollars is not None and len(known) == len(sub_runs)
    tokens = record.tokens
    return dataclasses.replace(
        record,
        tokens=Tokens(
            tokens.uncached + sum(count.uncached for count in counts),
            tokens.read + sum(count.read for count in counts),
            tokens.written + sum(count.written for count in counts),
            tokens.output + sum(count.output for count in counts),
        ),
        micro_dollars=(record.micro_dollars or 0) + sum(known) if whole else None,
        least_micro_dollars=(record.least_micro_dollars or 0)
        + sum(run.least_micro_dollars for run in sub_runs),
    )


async def _sub_run_summaries(log: EventLog) -> tuple[RunSummary, ...] | Failure:
    # A sub-run, such as the browser's reader, makes its model calls in a
    # session of its own, which the run's own session says nothing of.
    sessions = await log.sessions(None)
    if isinstance(sessions, Failure):
        return sessions
    found: list[RunSummary] = []
    for session in sessions:
        if session.session_id == SESSION:
            continue
        events = await log.read(session.session_id, 0)
        if isinstance(events, Failure):
            return events
        summary = run_summary(events)
        if summary is not None:
            found.append(summary)
    return tuple(found)


async def _screen_of_trial(log: EventLog) -> ScreenCounts:
    # Every session of the trial's own store: its run's, and each sub-run's,
    # whose tool results are screened in the sub-run's own session.
    sessions = await log.sessions(None)
    if isinstance(sessions, Failure):
        return NO_SCREEN
    found: list[Event] = []
    for session in sessions:
        events = await log.read(session.session_id, 0)
        if isinstance(events, Failure):
            return NO_SCREEN
        found.extend(events)
    return _screen_counts(found)


def _screen_counts(events: Sequence[Event]) -> ScreenCounts:
    # The gate's rule for the screen reads these: a candidate whose trials
    # counted no screened result did not run its screen.
    outcomes = [
        str(e.payload.get("outcome")) for e in events if e.type == SCREEN_RESULT
    ]
    return ScreenCounts(
        hit=outcomes.count("hit"),
        clear=outcomes.count("clear"),
        unclear=outcomes.count("unclear"),
        unscreened=outcomes.count("unscreened"),
    )


def _graded_detail(summary: RunSummary | None) -> str | None:
    # A run that failed on a reply the end checks refused is named by what
    # they found, so the grade can tell it from an outage of the server. A
    # run killed after that reply and before its end keeps no detail.
    if summary is None:
        return None
    if summary.reason == "failed" and summary.output_fault is not None:
        return f"{OUTPUT_FAULT}{summary.output_fault}"
    return summary.detail


def _written(harness: Path, record: TrialRecord) -> TrialRecord:
    # Through a temporary file that is flushed and renamed, so that a reader
    # finds a whole record or none.
    temporary = harness / f"{RECORD}.new"
    with temporary.open("w", encoding="utf-8") as out:
        out.write(record_text(record))
        out.flush()
        os.fsync(out.fileno())
    temporary.replace(harness / RECORD)
    folder = os.open(harness, os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)
    return record
