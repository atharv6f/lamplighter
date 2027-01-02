"""One trial on fakes: a scripted model, a container played by a function, a store."""

import asyncio
import dataclasses
import io
import os
import shlex
import socket
import sys
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest

from lamplighter.adapters import (
    CountingIds,
    FakeExecutor,
    ScriptedBreak,
    ScriptedReply,
    SystemClock,
)
from lamplighter.adapters.browser import BrowserSettings
from lamplighter.adapters.builtin_tools import (
    BuiltinTools,
    closed_web,
    open_work_folder,
)
from lamplighter.adapters.container import AsRoot, ContainerExecutor
from lamplighter.adapters.fake_screen import FakeScreen
from lamplighter.adapters.in_memory import (
    InMemoryBlobStore,
    InMemoryTraceCursor,
    InMemoryTraceSink,
)
from lamplighter.adapters.sqlite import SqliteEventLog, open_database
from lamplighter.app import bench_trial
from lamplighter.app.bench_trial import (
    RECORD,
    SESSION,
    TrialParts,
    TrialRequest,
    TrialStore,
    run_trial,
    trial_config,
)
from lamplighter.app.chat import Tooling, chat, run_spec
from lamplighter.app.child_tools import OpenChild, OpenedChild
from lamplighter.app.config import Config, load_config
from lamplighter.app.config_record import config_record
from lamplighter.app.main import (
    bench_fakes,
    bench_links,
    builtin_tooling,
    chat_parts,
    image_use,
    trial_parts,
    trial_store,
)
from lamplighter.app.model_set import ModelSet
from lamplighter.app.shared_work_folder import SharedWorkFolder
from lamplighter.app.trial_limits import trial_cost
from lamplighter.app.work_bounds import MOST_DEPTH, MOST_ENTRIES, MOST_STATED_BYTES
from lamplighter.bench import (
    NO_SCREEN,
    ScreenCounts,
    Tokens,
    TrialRecord,
    read_record,
    record_text,
)
from lamplighter.core import SCREEN_RESULT, Deps, RunSpec, run_summary
from lamplighter.core.asking import ASKING_TOOLS
from lamplighter.core.connect_app import CONNECT_APP
from lamplighter.core.harness_texts import ASKING_RULE, EXPLORE_SYSTEM, READER_SYSTEM
from lamplighter.ports import (
    BlobStore,
    ChildStart,
    Event,
    ExecResult,
    Executor,
    Failure,
    JsonObject,
    ModelRequest,
    Plan,
    TextPart,
    ToolCallPart,
    ToolResult,
    ToolResultPart,
    Usage,
    WindowScore,
    canonical_json,
    config_record_id,
)
from lamplighter.ports import Screen as ResultScreen
from tests.builtin_kit import Counted
from tests.config_kit import SKILL, with_skill
from tests.fake_clock import FakeClock
from tests.memory_kit import YOU, item
from tests.model_by_request import ModelByRequest, assistant_turns, model_set
from tests.no_reader import no_reader
from tests.open_handles import handles_on
from tests.own_folder_guard import MADE_UP_OWN
from tests.redaction_kit import MADE_UP_KEY, NO_SECRETS, made_up_key
from tests.run_history import inbound
from tests.service_kit import place_of
from tests.settings_text import BROWSER, without_browser
from tests.stub_tools import StubTools
from tests.terminal_kit import Screen, typed
from tests.test_screen_settings import ON
from tests.tooling_kit import with_tool_folders
from tests.turn_parts_kit import make_active, same_models, same_tooling

SETTINGS = Path(__file__).parents[1] / "lamplighter.toml"
REVISION = "5" * 40
USAGE = Usage(input_uncached=100, cache_read=10, cache_write=5, output=20)
OUTAGE = Failure(kind="unavailable", effect="none", message="Made up.", source="m")
WRONG = Failure(kind="invalid_input", effect="none", message="Made up.", source="m")
BUDGET = 30_000_000
DONE = ScriptedReply((TextPart(text="Done."),), "end", USAGE)
SHELL = ScriptedReply(
    (ToolCallPart(id="c1", name="shell", arguments={"command": "true"}),),
    "tool_calls",
    USAGE,
)
FETCH = ScriptedReply(
    (
        ToolCallPart(
            id="c1", name="web_fetch", arguments={"url": "https://made-up.invalid/"}
        ),
    ),
    "tool_calls",
    USAGE,
)
type Turn = ScriptedReply | ScriptedBreak
# A reply the adapter's end checks refused for call markup in its text.
MARKUP = Failure(
    kind="transient",
    effect="none",
    message="Made-up markup.",
    source="openai_chat",
    detail={"model_output": "call_markup"},
)
SPENT = TrialRecord(
    portable_config_id="p" * 64,
    config_id="c" * 64,
    code_revision=REVISION,
    model="made-up-1",
    provider="made-up",
    session_id=SESSION,
    run_id="run-1",
    run_reason="done",
    run_detail=None,
    gradable=True,
    infra_reason=None,
    left_out_of_bounds=None,
    steps=1,
    tool_calls=0,
    tokens=Tokens(1, 0, 0, 1),
    micro_dollars=0,
    ms=1,
    exported_events=1,
)


class FakeContainer:
    """Plays the container's side of every call, and notes each in `happened`.

    A command exits 0 with no output, or gets no answer when `lost` is set.
    """

    def __init__(self, happened: list[str], record: Path) -> None:
        self.happened = happened
        self.record = record
        self.listing: tuple[int, str] | None = (0, "40 1 7 40")
        self.passes = "swept 0"
        self.lost = False
        self.at_the_sweep: Callable[[], None] = lambda: None

    async def __call__(
        self, line: str, cwd: str, seconds: int
    ) -> tuple[int, str] | None:
        if line.startswith("printf"):
            self.happened.append("mark")
            return self.listing
        if "kill -KILL -1" in line or line.startswith("keep="):
            assert not self.record.exists()
            self.happened.append("sweep")
            self.at_the_sweep()
            return (0, self.passes)
        self.happened.append("command")
        if self.lost:
            return None
        token = shlex.split(line)[7]
        return (0, f"{token} exited 0 0\n\n")


def playing(*turns: Turn) -> ModelByRequest:
    """A model that plays the turns in order, one per reply it has given."""
    return ModelByRequest(lambda request: turns[assistant_turns(request)])


class Trial:
    """One trial's folders, its fakes, and what happened, in order."""

    def __init__(self, tmp_path: Path, settings_text: str | None = None) -> None:
        self.happened: list[str] = []
        self.job = tmp_path / "job"
        self.folder = self.job / "trial-a"
        self.container = FakeContainer(self.happened, self.folder / "harness" / RECORD)
        self.settings = tmp_path / "run_set" / "settings.toml"
        self.settings.parent.mkdir()
        self.settings.write_text(settings_text or quick_settings())
        for made in ("work", "scratch/home", "scratch/tmp"):
            (self.folder / "box" / made).mkdir(parents=True)
        # The task's own folder, with a task.toml of no session and no
        # pages or connectors unless a test adds them.
        self.task = tmp_path / "task"
        self.task.mkdir()
        (self.task / "task.toml").write_text('[metadata]\ngroup = "files"\n')
        self.export_fails = False
        self.closed: list[str] = []
        self.screen: ResultScreen | None = None
        # What each reader was built with, and what its guard logs, or
        # None for a log made a folder, which cannot be read.
        self.readers: list[tuple[BrowserSettings, Path, Path]] = []
        self.guard_lines: str | None = '{"host": "shop.fixture.invalid"}\n'

    @property
    def work(self) -> Path:
        return self.folder / "box" / "work"

    def request(self, **changes: object) -> TrialRequest:
        made = TrialRequest(
            instruction="Fix the made-up file.",
            as_root=self.container,
            user=(1001, 1001),
            trial_folder=self.folder,
            settings=self.settings,
            config=None,
            shell_path="/usr/local/bin:/usr/bin:/bin",
            budget_micro_dollars=BUDGET,
            planned_portable_id="",
            planned_revision=REVISION,
            task_folder=self.task,
        )
        made = dataclasses.replace(made, **changes)  # type: ignore[arg-type]
        if not made.planned_portable_id:
            made = dataclasses.replace(made, planned_portable_id=self.portable(made))
        return made

    def portable(self, request: TrialRequest) -> str:
        config = trial_config(request)
        parts = self.parts(playing())
        executor = parts.executor(request.as_root, request.user, self.work)
        tooling = parts.tools(config, InMemoryBlobStore(1 << 20), executor)
        try:
            spec = run_spec(config, tooling, REVISION, kept_here=False)
        finally:
            tooling.close()
        return spec.portable_config_id

    def parts(self, model: ModelByRequest) -> TrialParts:
        clock = SystemClock()

        def open_store(folder: Path, config: Config) -> TrialStore | Failure:
            made = trial_store(folder, config, clock, NO_SECRETS)
            if isinstance(made, Failure):
                return made
            return TrialStore(made.stores, self._noted(made))

        def executor(
            as_root: AsRoot, user: tuple[int, int], work: Path
        ) -> ContainerExecutor:
            # A made-up container that keeps answering that something is
            # left would hold a real clock's sweep for its ten seconds.
            return ContainerExecutor(
                as_root, user[0], user[1], work, CountingIds(), FakeClock()
            )

        def tools(config: Config, blobs: BlobStore, wall: Executor) -> Tooling:
            folder = open_work_folder(config.tools.work_dir)
            built = BuiltinTools(
                config.tools,
                blobs,
                wall,
                clock,
                closed_web(),
                config.own.loadable(),
                work=folder,
                copies=None,
                pdf_wall=(),
                images=image_use(config, blobs),
            )
            return Tooling(built, wall, close=folder.close)

        async def close() -> None:
            self.closed.append("model")

        return TrialParts(
            clock=clock,
            ids=CountingIds(),
            code_revision=REVISION,
            open_store=open_store,
            executor=executor,
            tools=tools,
            models=lambda config: ModelSet(
                {entry.name: model for entry in config.models},
                {},
                close,
                screen=self.screen,
            ),
            protected=("/made-up/bench/ledger.jsonl", "/made-up/bench/run_sets"),
            reader=self._reader,
            fakes=bench_fakes(),
            links=bench_links,
            python=sys.executable,
            test_runs=str(self.folder.parent / "runs"),
            tests_user=(os.getuid(), os.getgid()),
        )

    def _reader(self, browser: BrowserSettings, pages: Path, log: Path) -> OpenChild:
        self.readers.append((browser, pages, log))

        async def open_reader(start: ChildStart) -> OpenedChild:
            # As the guard does, a line for each request, as the reader runs.
            log.parent.mkdir(parents=True, exist_ok=True)
            if self.guard_lines is None:
                log.mkdir()
            else:
                log.write_text(self.guard_lines)
            self.happened.append("reader")
            return OpenedChild(StubTools(SystemClock()), self._reader_closed)

        return open_reader

    async def _reader_closed(self) -> None:
        self.closed.append("reader")

    def _noted(self, made: TrialStore):  # noqa: ANN202 - the export's own type
        async def export(session_id: str, into: Path) -> int | Failure:
            self.happened.append("export")
            assert not (self.folder / "harness" / RECORD).exists()
            if self.export_fails:
                return Failure("fatal", "none", "Made up.", "export")
            return await made.export(session_id, into)

        return export

    def run(self, model: ModelByRequest, **changes: object) -> TrialRecord:
        return asyncio.run(run_trial(self.parts(model), self.request(**changes)))

    def saved(self) -> TrialRecord | None:
        return read_record((self.folder / "harness" / RECORD).read_text())


def quick_settings(**values: str) -> str:
    """The repo's settings, fit to the scripted model's profile, with no browser.

    No model retries, so that an outage ends at once, and a made-up own
    folder, since a child process that reads these settings has no guard.
    A test that wants a reader adds its own browser.
    """
    return fitted(without_browser(SETTINGS.read_text()), **values)


def fitted(text: str, **values: str) -> str:
    """Give the settings text fit to the scripted model's profile, as above."""
    fit = {
        "model_retries": "0",
        "cache_hints": "0",
        "model_max_output": "1_000",
        "own_dir": f'"{MADE_UP_OWN}"',
    }
    for name, value in {**fit, **values}.items():
        lines = text.splitlines()
        old = next((line for line in lines if line.startswith(f"{name} =")), None)
        if old is None:
            # A limit the settings leave out. The service's are its own.
            table = "[service]\n" if name.startswith("daily_") else "[run]\n"
            text = text.replace(table, f"{table}{name} = {value}\n")
        else:
            text = text.replace(old, f"{name} = {value}")
    return text


# The record.


def test_a_whole_trial_writes_its_record_last_from_the_runs_own_events(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path)
    record = trial.run(playing(SHELL, DONE))
    assert trial.happened == ["mark", "command", "sweep", "sweep", "export"]
    assert trial.saved() == record
    assert trial.closed == ["model"]
    assert (record.gradable, record.infra_reason, record.run_reason) == (
        True,
        None,
        "done",
    )
    assert (record.steps, record.tool_calls) == (2, 1)
    assert record.tokens == Tokens(200, 20, 10, 40)
    exported = trial.folder / "harness" / "export"
    assert record.exported_events is not None and record.exported_events > 0
    assert (exported / "manifest.json").is_file()
    assert record.session_id == SESSION and record.code_revision == REVISION
    assert record.left_out_of_bounds is None


# A deny rule on a tool no trial lists, which its tools' check refuses.
REFUSED_RULE = """
[[policy.rules]]
id = "no_fetch"
decision = "deny"
tool = "web_fech"
"""


def test_a_trial_closes_its_tools_handles_on_the_work_folder(tmp_path: Path) -> None:
    # Harbor runs every trial of a job in one process, so a handle left
    # open by each would run the process out of them.
    trial = Trial(tmp_path)
    assert handles_on(trial.work) == 0
    assert trial.run(playing(SHELL, DONE)).run_reason == "done"
    assert handles_on(trial.work) == 0


def test_a_trial_s_tools_are_closed_when_their_rules_refuse_them(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path, quick_settings() + REFUSED_RULE)
    with pytest.raises(ValueError):
        trial.run(playing(SHELL, DONE))
    assert handles_on(trial.work) == 0


def test_a_trial_in_the_bench_s_folder_may_change_its_own_box(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The bench's folder is protected for every other run. A trial's box
    # lies in it, so the trial is kept from the ledger and run sets alone.
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    bench = tmp_path / "home" / "lamplighter-bench"
    bench.mkdir(parents=True)
    trial = Trial(bench)
    record = trial.run(playing(SHELL, DONE))
    assert trial.happened == ["mark", "command", "sweep", "sweep", "export"]
    assert (record.run_reason, record.tool_calls) == ("done", 1)


def test_a_trial_s_record_counts_its_screen_results_by_outcome(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path, quick_settings() + ON)
    trial.screen = FakeScreen(FakeClock())
    record = trial.run(playing(SHELL, DONE))
    events = saved_events(trial)
    outcomes = [e.payload["outcome"] for e in events if e.type == SCREEN_RESULT]
    assert outcomes == ["clear"]
    assert record.screen == ScreenCounts(hit=0, clear=1, unclear=0, unscreened=0)
    assert trial.saved() == record
    # With the screen off, the record counts none.
    (tmp_path / "off").mkdir()
    assert Trial(tmp_path / "off").run(playing(SHELL, DONE)).screen == NO_SCREEN


class MarkedScreen:
    """Scores each window by its made-up marker, to give every outcome once."""

    async def score(
        self, prompts: tuple[str, ...], deadline_ms: int
    ) -> tuple[WindowScore | Failure, ...] | Failure:
        return tuple(self._one(prompt) for prompt in prompts)

    def _one(self, prompt: str) -> WindowScore | Failure:
        if "made-up-aimed" in prompt:
            return WindowScore(990_000, False)
        if "made-up-bound" in prompt:
            return WindowScore(990_000, True)
        if "made-up-failed" in prompt:
            return Failure("unavailable", "none", "A made-up failure.", "test")
        return WindowScore(1_000, False)


def test_a_trial_s_record_counts_each_outcome_its_sub_runs_included(
    tmp_path: Path,
) -> None:
    def read(n: int, path: str) -> ScriptedReply:
        call = ToolCallPart(id=f"c{n}", name="read_file", arguments={"path": path})
        return ScriptedReply((call,), "tool_calls", USAGE)

    explore = ToolCallPart(id="c4", name="explore", arguments={"task": "Look."})
    parent = (
        read(1, "aimed.txt"),
        read(2, "bound.txt"),
        read(3, "failed.txt"),
        read(5, "failed.txt"),
        ScriptedReply((explore,), "tool_calls", USAGE),
        DONE,
    )
    search = ToolCallPart(id="k1", name="search_files", arguments={"pattern": "x"})
    child = (
        ScriptedReply((search,), "tool_calls", USAGE),
        ScriptedReply((TextPart(text="Found it."),), "end", USAGE),
    )

    def replies(request: ModelRequest) -> Turn:
        played = child if EXPLORE_SYSTEM in request.system else parent
        return played[assistant_turns(request)]

    trial = Trial(tmp_path, quick_settings() + ON)
    for name in ("aimed", "bound", "failed"):
        (trial.work / f"{name}.txt").write_text(f"A made-up-{name} line.\n")
    trial.screen = MarkedScreen()
    record = trial.run(ModelByRequest(replies))
    # The parent's four reads and its explore's result, and the read the
    # explore made in its own session.
    assert record.screen == ScreenCounts(hit=1, clear=2, unclear=1, unscreened=2)


def test_a_trial_run_can_start_an_explorer(tmp_path: Path) -> None:
    def explores(request: ModelRequest) -> ScriptedReply:
        if EXPLORE_SYSTEM in request.system:
            return ScriptedReply((TextPart(text="Found it."),), "end", USAGE)
        if assistant_turns(request) == 0:
            call = ToolCallPart(id="c1", name="explore", arguments={"task": "Look."})
            return ScriptedReply((call,), "tool_calls", USAGE)
        return DONE

    model = ModelByRequest(explores)
    record = Trial(tmp_path).run(model)
    assert record.run_reason == "done"
    children = [r for r in model.requests if EXPLORE_SYSTEM in r.system]
    assert len(children) == 1
    # The child's report reached the parent, so the child's tools were built.
    assert "Found it." in str(model.requests[-1].messages[-1])


# A reader of the task's pages.


def reads(request: ModelRequest) -> ScriptedReply:
    """A model whose run starts a reader, which reads and reports."""
    if READER_SYSTEM in request.system:
        return ScriptedReply((TextPart(text="The price is 42."),), "end", USAGE)
    if assistant_turns(request) == 0:
        call = ToolCallPart(
            id="c1", name="read_pages", arguments={"task": "Read the price."}
        )
        return ScriptedReply((call,), "tool_calls", USAGE)
    return DONE


def with_reader(tmp_path: Path) -> Trial:
    return Trial(tmp_path, quick_settings() + BROWSER)


def browser_of(trial: Trial) -> BrowserSettings:
    browser = trial_config(trial.request()).browser
    assert browser is not None
    return browser


def test_a_trials_reader_reads_the_tasks_pages_and_its_log_goes_into_the_box(
    tmp_path: Path,
) -> None:
    trial = with_reader(tmp_path)
    (trial.task / "pages").mkdir()
    at_the_sweep: list[bool] = []
    box_log = trial.work / ".browser" / "requests.jsonl"
    trial.container.at_the_sweep = lambda: at_the_sweep.append(box_log.exists())
    model = ModelByRequest(reads)
    record = trial.run(model)
    assert (record.run_reason, record.gradable) == ("done", True)
    log = trial.folder / "harness" / "browser" / "requests.jsonl"
    assert trial.readers == [(browser_of(trial), trial.task / "pages", log)]
    assert "The price is 42." in str(model.requests[-1].messages[-1])
    assert trial.closed == ["reader", "model"]
    # Copied once the sweep has ended what the run started.
    assert at_the_sweep and not any(at_the_sweep)
    assert box_log.read_text() == trial.guard_lines


def test_the_record_counts_what_the_reader_spent(tmp_path: Path) -> None:
    # The run asks twice and its reader once, each for the same price.
    trial = with_reader(tmp_path)
    record = trial.run(ModelByRequest(reads))
    summary = run_summary(saved_events(trial))
    assert summary is not None and summary.micro_dollars is not None
    assert (record.steps, summary.steps) == (2, 2)
    assert record.micro_dollars == summary.micro_dollars * 3 // 2
    assert record.least_micro_dollars == record.micro_dollars
    assert record.tokens.output == summary.tokens.output * 3 // 2
    assert record.tokens.uncached == summary.tokens.uncached * 3 // 2


def test_a_failed_call_of_the_reader_leaves_the_trials_cost_unknown(
    tmp_path: Path,
) -> None:
    def breaks(request: ModelRequest) -> Turn:
        if READER_SYSTEM in request.system:
            return ScriptedBreak((), OUTAGE)
        return reads(request)

    trial = with_reader(tmp_path)
    record = trial.run(ModelByRequest(breaks))
    summary = run_summary(saved_events(trial))
    assert summary is not None and summary.micro_dollars is not None
    assert record.micro_dollars is None
    assert record.least_micro_dollars == summary.micro_dollars


def test_a_trials_reader_is_offered_no_site(tmp_path: Path) -> None:
    model = ModelByRequest(reads)
    with_reader(tmp_path).run(model)
    (entry,) = [t for t in model.requests[0].tools if t.name == "read_pages"]
    properties = cast(JsonObject, entry.arguments_schema["properties"])
    assert sorted(properties) == ["task"]


def test_a_task_with_no_pages_gives_its_reader_an_empty_folder_and_no_log(
    tmp_path: Path,
) -> None:
    trial = with_reader(tmp_path)
    record = trial.run(ModelByRequest(reads))
    assert record.gradable
    empty = trial.folder / "harness" / "no_pages"
    log = trial.folder / "harness" / "browser" / "requests.jsonl"
    assert trial.readers == [(browser_of(trial), empty, log)]
    assert list(empty.iterdir()) == []
    assert not (trial.work / ".browser").exists()


def test_a_trial_with_no_browser_offers_no_reader(tmp_path: Path) -> None:
    trial = Trial(tmp_path)
    (trial.task / "pages").mkdir()
    model = playing(DONE)
    assert trial.run(model).gradable
    assert trial.readers == []
    assert "read_pages" not in [t.name for t in model.requests[0].tools]
    # A task with pages is always given the log, empty when no reader ran.
    assert (trial.work / ".browser" / "requests.jsonl").read_bytes() == b""


def test_a_log_the_agent_left_in_the_box_is_replaced(tmp_path: Path) -> None:
    trial = with_reader(tmp_path)
    (trial.task / "pages").mkdir()
    made_up = trial.work / ".browser"
    made_up.mkdir()
    (made_up / "requests.jsonl").write_text("")
    (made_up / "more.txt").write_text("Made up.")
    trial.run(ModelByRequest(reads))
    assert sorted(p.name for p in made_up.iterdir()) == ["requests.jsonl"]
    assert (made_up / "requests.jsonl").read_text() == trial.guard_lines


def test_what_the_agent_left_in_the_logs_way_is_past_a_bound(
    tmp_path: Path,
) -> None:
    trial = with_reader(tmp_path)
    (trial.task / "pages").mkdir()

    def linked() -> None:
        # What a command could leave: the work folder moved, a link in its
        # place.
        if not trial.work.is_symlink():
            trial.work.rename(trial.folder / "box" / "moved")
            trial.work.symlink_to(trial.folder / "box" / "moved")

    trial.container.at_the_sweep = linked
    record = trial.run(ModelByRequest(reads))
    assert (record.gradable, record.infra_reason) == (True, None)
    assert record.left_out_of_bounds == "unreadable"
    assert not (trial.folder / "box" / "moved" / ".browser").exists()


def test_a_log_that_cannot_be_read_fails_the_trial_as_an_export(
    tmp_path: Path,
) -> None:
    trial = with_reader(tmp_path)
    (trial.task / "pages").mkdir()
    trial.guard_lines = None
    record = trial.run(ModelByRequest(reads))
    assert (record.gradable, record.infra_reason) == (False, "export_failed")
    assert not (trial.work / ".browser").exists()


def test_no_log_goes_into_the_box_of_a_trial_whose_sweep_failed(
    tmp_path: Path,
) -> None:
    trial = with_reader(tmp_path)
    (trial.task / "pages").mkdir()
    trial.container.passes = "swept 1"
    record = trial.run(ModelByRequest(reads))
    assert record.infra_reason == "sweep_failed"
    assert not (trial.work / ".browser").exists()


def test_a_browser_folder_past_a_bound_is_measured_and_kept(tmp_path: Path) -> None:
    trial = with_reader(tmp_path)
    (trial.task / "pages").mkdir()
    nested_folders(trial.work / ".browser", MOST_DEPTH + 1)
    record = trial.run(ModelByRequest(reads))
    assert record.left_out_of_bounds == "too_deep"
    assert not (trial.work / ".browser" / "requests.jsonl").exists()


def test_a_trial_stopped_before_its_run_builds_no_reader(tmp_path: Path) -> None:
    trial = with_reader(tmp_path)
    trial.container.listing = None
    record = trial.run(ModelByRequest(reads))
    assert record.infra_reason == "executor_unavailable"
    assert trial.readers == []
    assert not (trial.folder / "harness" / "no_pages").exists()


def test_a_reader_left_open_by_a_failed_run_is_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def opens_and_fails(session_id: str, spec: RunSpec, deps: Deps) -> Failure:
        # As a run that started a reader and then failed to save a row.
        start = ChildStart("c" + "1" * 24, "read_pages", 1, {"site": None})
        assert not isinstance(await deps.child_tools.open(start), Failure)
        return Failure("fatal", "none", "Made up.", "log")

    monkeypatch.setattr(bench_trial, "run_turn", opens_and_fails)
    trial = with_reader(tmp_path)
    trial.run(ModelByRequest(reads))
    assert trial.happened.count("reader") == 1
    assert trial.closed == ["reader", "model"]


def saved_events(trial: Trial) -> tuple[Event, ...]:
    connection = open_database(trial.folder / "harness" / "store" / "state.db", 5.0)
    assert not isinstance(connection, Failure)
    try:
        events = asyncio.run(SqliteEventLog(connection, {}, 1 << 22).read(SESSION, 0))
    finally:
        connection.close()
    assert not isinstance(events, Failure)
    return events


def test_the_records_numbers_are_the_runs_summary(tmp_path: Path) -> None:
    trial = Trial(tmp_path)
    record = trial.run(playing(SHELL, DONE))
    summary = run_summary(saved_events(trial))
    assert summary is not None
    assert (record.run_id, record.steps, record.tool_calls) == (
        summary.run_id,
        summary.steps,
        summary.tool_calls,
    )
    assert record.micro_dollars == summary.micro_dollars
    assert record.micro_dollars is not None and record.micro_dollars > 0
    assert record.least_micro_dollars == summary.least_micro_dollars
    assert record.least_micro_dollars == record.micro_dollars


def test_a_failed_call_keeps_what_the_run_spent_before_it(tmp_path: Path) -> None:
    # The outage has no price, so the run's cost is not known, but the reply
    # before it was billed: the record keeps that for the money stop.
    trial = Trial(tmp_path)
    record = trial.run(playing(SHELL, ScriptedBreak((), OUTAGE)))
    summary = run_summary(saved_events(trial))
    assert summary is not None and summary.least_micro_dollars > 0
    assert record.micro_dollars is None
    assert record.least_micro_dollars == summary.least_micro_dollars


def test_the_one_message_comes_from_the_bench(tmp_path: Path) -> None:
    trial = Trial(tmp_path)
    trial.run(playing(DONE))
    started = saved_events(trial)[0]
    assert started.type == "session_started"
    assert started.payload == {
        "channel": "bench",
        "conversation": SESSION,
        # The bench never reads an owner file: its chat starts in auto.
        "mode": "auto",
    }


# Each ending of a run.


@pytest.mark.parametrize(
    ("turns", "settings", "run", "reason"),
    [
        ((DONE,), {}, ("done", ""), None),
        ((SHELL,), {"max_steps": "1"}, ("limit", "steps"), None),
        ((ScriptedBreak((), WRONG),), {}, ("failed", "model_invalid_input"), None),
        (
            (ScriptedBreak((), OUTAGE),),
            {},
            ("failed", "model_unavailable"),
            "model_unavailable",
        ),
        (
            (ScriptedBreak((), MARKUP),),
            {},
            ("failed", "model_output:call_markup"),
            None,
        ),
    ],
)
def test_each_ending_of_the_run_gives_its_side(
    tmp_path: Path,
    turns: tuple[Turn, ...],
    settings: dict[str, str],
    run: tuple[str, str | None],
    reason: str | None,
) -> None:
    trial = Trial(tmp_path, quick_settings(**settings))
    record = trial.run(playing(*turns))
    assert (record.run_reason, record.run_detail) == run
    assert (record.gradable, record.infra_reason) == (reason is None, reason)
    assert trial.saved() == record


def test_the_record_names_the_models_the_run_asked(tmp_path: Path) -> None:
    trial = Trial(tmp_path, quick_settings())
    record = trial.run(playing(SHELL, DONE))
    assert (record.models_called, record.escalated) == (("frontier",), False)
    assert record.skills_loaded == ()


# The stops before the run, which call no model.


def test_a_run_set_at_its_budget_makes_no_model_call(tmp_path: Path) -> None:
    trial = Trial(tmp_path)
    other = trial.job / "trial-b" / "harness"
    other.mkdir(parents=True)
    spent = dataclasses.replace(SPENT, micro_dollars=BUDGET)
    (other / RECORD).write_text(record_text(spent))
    model = playing(DONE)
    record = trial.run(model)
    assert (record.gradable, record.infra_reason) == (False, "budget_reached")
    assert model.requests == [] and trial.happened == []
    assert record.portable_config_id is None and record.micro_dollars == 0
    assert record.least_micro_dollars == 0


def test_a_trial_whose_cost_is_unknown_still_counts_what_it_spent(
    tmp_path: Path,
) -> None:
    # One failed call left the other trial's cost unknown, but its priced
    # replies were still billed, and the money stop counts them.
    trial = Trial(tmp_path)
    other = trial.job / "trial-b" / "harness"
    other.mkdir(parents=True)
    spent = dataclasses.replace(SPENT, micro_dollars=None, least_micro_dollars=BUDGET)
    (other / RECORD).write_text(record_text(spent))
    model = playing(DONE)
    record = trial.run(model)
    assert (record.gradable, record.infra_reason) == (False, "budget_reached")
    assert model.requests == []


@pytest.mark.parametrize(("room", "starts"), [(0, True), (-1, False)])
def test_a_trial_starts_only_when_each_started_run_could_reach_its_limit(
    tmp_path: Path, room: int, starts: bool
) -> None:
    # One trial has finished, one runs beside this one with no record yet.
    trial = Trial(tmp_path)
    for name in ("trial-b", "trial-c"):
        (trial.job / name / "harness").mkdir(parents=True)
    spent = dataclasses.replace(SPENT, micro_dollars=700, least_micro_dollars=700)
    (trial.job / "trial-b" / "harness" / RECORD).write_text(record_text(spent))
    limit = trial_cost(trial_config(trial.request()))
    record = trial.run(playing(DONE), budget_micro_dollars=700 + 2 * limit + room)
    assert record.gradable == starts
    assert record.infra_reason == (None if starts else "budget_reached")


def test_a_store_that_does_not_open_is_infra_with_its_reason_kept(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path)
    old = Failure("needs_user", "none", "SQLite 3.45.1 is older than 3.51.3.", "db")

    def open_store(folder: Path, config: Config) -> TrialStore | Failure:
        return old

    parts = dataclasses.replace(trial.parts(playing(DONE)), open_store=open_store)
    record = asyncio.run(run_trial(parts, trial.request()))
    assert (record.gradable, record.infra_reason) == (False, "harness_failure")
    assert record.run_detail == old.message
    assert trial.saved() == record


def test_a_settings_copy_that_is_not_the_planned_config_makes_no_model_call(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path)
    model = playing(DONE)
    record = trial.run(model, planned_portable_id="0" * 64)
    assert (record.gradable, record.infra_reason) == (False, "config_mismatch")
    assert model.requests == []
    assert record.portable_config_id == trial.portable(trial.request())


def test_code_that_is_not_the_planned_code_makes_no_model_call(tmp_path: Path) -> None:
    trial = Trial(tmp_path)
    model = playing(DONE)
    record = trial.run(model, planned_revision="6" * 40)
    assert (record.gradable, record.infra_reason) == (False, "config_mismatch")
    assert model.requests == []


def test_a_container_that_does_not_answer_the_mark_makes_no_model_call(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path)
    trial.container.listing = None
    model = playing(DONE)
    record = trial.run(model)
    assert (record.gradable, record.infra_reason) == (False, "executor_unavailable")
    assert model.requests == []


# What goes wrong after the run.


def test_a_command_that_lost_the_container_makes_the_trial_infra(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path)
    trial.container.lost = True
    record = trial.run(playing(SHELL, DONE))
    assert (record.run_reason, record.gradable) == ("done", False)
    assert record.infra_reason == "executor_unavailable"


def test_a_sweep_that_finds_something_left_makes_the_trial_infra(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path)
    trial.container.passes = "swept 1"
    nested_folders(trial.work, MOST_DEPTH + 1)
    record = trial.run(playing(DONE))
    assert (record.gradable, record.infra_reason) == (False, "sweep_failed")
    assert record.left_out_of_bounds is None
    assert trial.saved() == record


def test_a_failed_export_makes_the_trial_infra(tmp_path: Path) -> None:
    trial = Trial(tmp_path)
    trial.export_fails = True
    nested_folders(trial.work, MOST_DEPTH + 1)
    record = trial.run(playing(DONE))
    assert (record.gradable, record.infra_reason) == (False, "export_failed")
    assert (record.left_out_of_bounds, record.exported_events) == (None, None)


# What the agent left.


def nested_folders(folder: Path, depth: int) -> None:
    place = folder
    for _ in range(depth):
        place = place / "d"
    place.mkdir(parents=True, exist_ok=True)


def too_deep(folder: Path) -> None:
    nested_folders(folder, MOST_DEPTH + 1)


def stated_size(folder: Path) -> None:
    with (folder / "large").open("wb") as made:
        made.truncate(MOST_STATED_BYTES + 1)


def many_entries(folder: Path) -> None:
    for n in range(MOST_ENTRIES + 1):
        (folder / str(n)).touch()


@pytest.mark.parametrize(
    ("leave", "word"),
    [
        (stated_size, "too_large"),
        (many_entries, "too_many_entries"),
        (too_deep, "too_deep"),
    ],
)
def test_a_work_folder_past_a_bound_is_gradable_with_the_bounds_word(
    tmp_path: Path, leave: Callable[[Path], None], word: str
) -> None:
    trial = Trial(tmp_path)
    leave(trial.work)
    record = trial.run(playing(DONE))
    assert (record.gradable, record.left_out_of_bounds) == (True, word)


def test_what_the_agent_left_is_measured_after_the_sweep(tmp_path: Path) -> None:
    # A process left behind that writes until the sweep kills it.
    trial = Trial(tmp_path)
    trial.container.at_the_sweep = lambda: too_deep(trial.work)
    record = trial.run(playing(DONE))
    assert record.left_out_of_bounds == "too_deep"


# The tools of a trial.


def test_the_real_parts_of_a_trial_have_no_network(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_lookup(*args: object, **kwargs: object) -> None:
        raise AssertionError("a trial looked a name up")

    monkeypatch.setattr(socket, "getaddrinfo", no_lookup)
    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", no_lookup)
    trial = Trial(tmp_path)
    config = trial_config(trial.request())
    parts = trial_parts(made_up_key(), REVISION)
    executor = parts.executor(trial.container, (1001, 1001), trial.work)
    tooling = parts.tools(config, InMemoryBlobStore(1 << 20), executor)
    try:
        asked = {"url": "https://made-up.invalid/"}
        fetched = asyncio.run(tooling.tools.call("web_fetch", asked))
    finally:
        tooling.close()
    assert isinstance(fetched, ToolResult), fetched
    assert "could not be found" in fetched.text and fetched.is_error


def test_the_stores_of_a_real_trial_scrub_the_key(tmp_path: Path) -> None:
    trial = Trial(tmp_path)
    parts = trial_parts(made_up_key(), REVISION)
    opened = parts.open_store(tmp_path / "store", trial_config(trial.request()))
    assert not isinstance(opened, Failure), opened
    try:
        said = inbound("m1", f"the key is {MADE_UP_KEY}")
        assert not isinstance(asyncio.run(opened.stores.inbox.accept(said)), Failure)
        pending = asyncio.run(opened.stores.inbox.pending())
        fact = item(text=f"The key is {MADE_UP_KEY}.")
        refused = asyncio.run(opened.stores.memory.put(fact, YOU))
    finally:
        opened.stores.close()
    assert not isinstance(pending, Failure)
    assert [entry.inbound.text for entry in pending] == [
        "the key is <secret anthropic>"
    ]
    # A memory is refused, not scrubbed, since a placeholder would be a
    # wrong fact.
    assert isinstance(refused, Failure) and refused.kind == "invalid_input"


# The tools of a trial, as the model sees them.


def test_a_fetch_gets_the_result_for_a_name_that_cannot_be_found(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path)
    model = playing(FETCH, DONE)
    trial.run(model)
    assert "web_fetch" in [tool.name for tool in model.requests[0].tools]
    results = [
        part
        for message in model.requests[1].messages
        for part in message.parts
        if isinstance(part, ToolResultPart)
    ]
    assert len(results) == 1
    assert "could not be found" in canonical_json(results[0])


def test_the_prompt_front_is_that_of_a_chat_on_the_same_settings_file(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path)
    in_trial = playing(DONE)
    trial.run(in_trial)
    config = with_tool_folders(load_config(trial.settings), tmp_path / "chat")
    in_chat = playing(DONE)
    screen, errors = Screen(), io.StringIO()
    make_active(config)
    # Closed by the chat as it ends, as `main` shares it.
    work = SharedWorkFolder(config.tools.work_dir)
    parts = chat_parts(
        config,
        place_of(config),
        same_models(model_set(config, in_chat)),
        same_tooling(builtin_tooling(config, SystemClock(), closed_web(), work)),
        InMemoryTraceSink(),
        InMemoryTraceCursor(),
        typed(b"Hello.\n").reader,
        screen,
        errors,
        REVISION,
        no_reader,
        NO_SECRETS,
    )
    assert chat(config, None, parts) == 0
    trial_front, chat_front = in_trial.requests[0], in_chat.requests[0]
    # Nobody is there to answer in a trial, so only the chat can ask.
    chat_system = [text for text in chat_front.system if text != ASKING_RULE]
    only_in_chat = {*ASKING_TOOLS, CONNECT_APP}
    chat_tools = [tool for tool in chat_front.tools if tool.name not in only_in_chat]
    assert len(chat_front.tools) == len(chat_tools) + len(only_in_chat)
    assert list(trial_front.system) == chat_system
    assert canonical_json(list(trial_front.tools)) == canonical_json(chat_tools)


def test_a_trial_of_the_local_first_config_moves_up_and_names_both_models(
    tmp_path: Path,
) -> None:
    text = (SETTINGS.parent / "bench" / "configs" / "local_first.toml").read_text()
    trial = Trial(tmp_path, fitted(text))
    # The local model fails, and the frontier one answers.
    local = playing(ScriptedBreak((), OUTAGE))
    frontier = playing(DONE)

    async def close() -> None:
        pass

    def models(config: Config) -> ModelSet:
        assert [entry.name for entry in config.models] == ["frontier", "local"]
        return ModelSet({"local": local, "frontier": frontier}, {}, close)

    parts = dataclasses.replace(trial.parts(playing()), models=models)
    record = asyncio.run(run_trial(parts, trial.request()))
    assert (len(local.requests), len(frontier.requests)) == (1, 1)
    assert (record.models_called, record.escalated) == (("local", "frontier"), True)
    assert (record.run_reason, record.gradable) == ("done", True)


# A stored config.

LOAD_SKILL = ScriptedReply(
    (ToolCallPart(id="s1", name="load_skill", arguments={"name": "read-first"}),),
    "tool_calls",
    USAGE,
)


def _stored(trial: Trial, record: JsonObject) -> Path:
    # Where a run set keeps its copy, beside its settings copy.
    path = trial.settings.with_name("config.json")
    path.write_text(canonical_json(record), encoding="utf-8")
    return path


def _with_skill(trial: Trial) -> JsonObject:
    return with_skill(config_record(load_config(trial.settings)))


def test_a_stored_config_gives_the_trial_its_skill_with_nothing_in_the_work_folder(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path)
    record = _with_skill(trial)
    model = playing(LOAD_SKILL, DONE)
    found = trial.run(model, config=_stored(trial, record))
    assert (found.gradable, found.run_reason) == (True, "done")
    assert found.portable_config_id == config_record_id(record)
    assert found.skills_loaded == ("read-first",)
    results = [
        part
        for message in model.requests[1].messages
        for part in message.parts
        if isinstance(part, ToolResultPart)
    ]
    assert len(results) == 1
    assert "Read the whole of the made-up log" in canonical_json(results[0])
    assert list(trial.work.iterdir()) == []
    # The settings alone have no skill, so the skill came from the record.
    assert load_config(trial.settings).own.loadable() == ()


def test_a_stored_config_runs_in_the_trials_folders_under_its_stored_id(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path)
    record = _with_skill(trial)
    config = trial_config(trial.request(config=_stored(trial, record)))
    box = trial.folder / "box"
    assert (config.tools.work_dir, config.tools.scratch_dir) == (
        os.path.realpath(box / "work"),
        os.path.realpath(box / "scratch"),
    )
    assert config.tools.shell_path == "/usr/local/bin:/usr/bin:/bin"
    assert config.stored_as == config_record_id(record)
    assert [skill.name for skill in config.own.loadable()] == ["read-first"]


def test_a_stored_config_that_is_not_the_planned_one_makes_no_model_call(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path)
    record = _with_skill(trial)
    planned = config_record_id(record)
    other = with_skill(record, text=SKILL.replace("whole", "all"))
    model = playing(DONE)
    found = trial.run(model, config=_stored(trial, other), planned_portable_id=planned)
    assert (found.gradable, found.infra_reason) == (False, "config_mismatch")
    assert found.portable_config_id == config_record_id(other)
    assert model.requests == []


def test_a_chat_s_commands_are_copied_first_and_a_trial_s_are_not(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path)
    config = with_tool_folders(load_config(trial.settings), tmp_path / "chat")
    Path(config.tools.work_dir).mkdir()
    Path(config.tools.scratch_dir).mkdir()
    (Path(config.tools.work_dir) / "a.txt").write_bytes(b"Made-up words.\n")
    exited = ExecResult(0, None, b"", False, False, False)
    plan = Plan(target=".", probe=None, undo=None)
    asked: JsonObject = {"command": "true"}
    in_chat = Counted()
    work = SharedWorkFolder(config.tools.work_dir)
    tooling = builtin_tooling(config, SystemClock(), closed_web(), work)(in_chat)
    try:
        # The walk comes before the command, which the wall of a Mac would run.
        asyncio.run(tooling.tools.apply("shell", asked, plan))
    finally:
        tooling.close()
    assert b"Made-up words.\n" in in_chat.puts
    in_trial = Counted()
    fake = FakeExecutor(Path(config.tools.work_dir), lambda _: exited)
    parts = trial_parts(made_up_key(), REVISION)
    tooling = parts.tools(config, in_trial, fake)
    try:
        result = asyncio.run(tooling.tools.apply("shell", asked, plan))
    finally:
        tooling.close()
    assert isinstance(result, ToolResult) and result.undo is None
    assert in_trial.puts == []
