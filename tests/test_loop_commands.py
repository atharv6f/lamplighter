"""The `loop` commands about failure cases, on the fakes and a made-up bench."""

import asyncio
import dataclasses
import io
import json
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from lamplighter import bench, core
from lamplighter.adapters import CountingIds
from lamplighter.adapters.in_memory import InMemoryRolloutLedger
from lamplighter.app.bench_cases import CHECK_OUTPUT, check_rules
from lamplighter.app.bench_commands import plan_experiment
from lamplighter.app.bench_run import run_experiment, run_loose
from lamplighter.app.capture_sources import EXPORTED_EVENTS
from lamplighter.app.config import Config, read_place
from lamplighter.app.loop_commands import (
    brief_type,
    list_failures,
    record_source,
    show_case,
    tag_case,
)
from lamplighter.app.loop_parts import LoopParts, read_known
from lamplighter.app.main import main
from lamplighter.app.model_set import ModelSet
from lamplighter.app.task_files import GATE
from lamplighter.bench import HARNESS, RULES_FILE
from lamplighter.core import case_id, trial_run
from lamplighter.core.packet import LINES_LEFT_OUT
from lamplighter.ports import (
    ConfigStore,
    Event,
    Failure,
    HarnessAgentSpec,
    RolloutRow,
    RunSetRow,
    SourceRow,
    TagRow,
    TextPart,
    ToolCallPart,
    TrialFacts,
    canonical_json,
    to_plain,
)
from tests.bench_kit import Bench
from tests.config_kit import file_store, settings_file
from tests.settings_text import GOOD
from tests.test_loop_try import no_log
from tests.test_transcript import END, event, replied, result, said

RUN_SET = "made-up-loose"
CANARY = "CANARY-5d1e"
# The proposer asks for up to 4,000 tokens, more than the made-up model's 2,000.
PROPOSER_SETTINGS = GOOD.replace("max_output = 2_000", "max_output = 8_000", 1)


def no_models(config: Config) -> ModelSet | Failure:
    raise AssertionError("a command that calls no model built the models")


class Loop:
    """A made-up bench with one loose run set on the dev tasks, and the loop's parts.

    The first dev task fails every trial, and each trial has an export and
    a check output in its folder.
    """

    def __init__(self, tmp_path: Path) -> None:
        self.bench = Bench(tmp_path)
        self.failing = self.dev()[0]
        self.bench.passes = lambda job, task, n: task != self.failing
        parts = self.bench.parts()
        loose = run_loose(parts, RUN_SET, HARNESS, (), self.bench.baseline, "", GATE)
        assert asyncio.run(loose) == 0
        self.rollout = InMemoryRolloutLedger()
        store = tmp_path / "store"
        text = PROPOSER_SETTINGS.replace('dir = "~/.lamplighter"', f'dir = "{store}"')
        self.settings = settings_file(tmp_path / "loop", text)
        self.place = read_place(self.settings)
        self.configs: ConfigStore = file_store(tmp_path / "configs")
        self.models: Callable[[Config], ModelSet | Failure] = no_models
        self.ids = CountingIds("loop")
        self.out = io.StringIO()
        self.errors = io.StringIO()
        for attempt in (1, 2, 3):
            self.write_trial(attempt, self.run_of(attempt))

    def dev(self) -> list[str]:
        text = (self.bench.root / "bench" / "split.toml").read_text()
        line = next(line for line in text.splitlines() if line.startswith("dev"))
        return json.loads(line.split("=", 1)[1])

    def held_out(self) -> list[str]:
        text = (self.bench.root / "bench" / "split.toml").read_text()
        line = next(line for line in text.splitlines() if line.startswith("held_out"))
        return json.loads(line.split("=", 1)[1])

    def folder(self, attempt: int, run_set: str = RUN_SET) -> Path:
        # The fake job runner names a trial's folder by its attempt from 0.
        return self.bench.trial_folders / run_set / f"{self.failing}__{attempt - 1}"

    def config_id(self) -> str:
        agent = self.bench.jobs.jobs[0].agent
        assert isinstance(agent, HarnessAgentSpec)
        return agent.portable_config_id

    def case(self, attempt: int, run_set: str = RUN_SET) -> str:
        return case_id("bench", trial_run(run_set, self.failing, attempt))

    def run_of(self, attempt: int) -> list[Event]:
        return [
            said(1, "Fix the made-up file."),
            replied(
                2,
                TextPart(text=f"Attempt {attempt}."),
                ToolCallPart(id="c1", name="read_file", arguments={"path": "a.txt"}),
            ),
            result(3, "c1", "port = 80"),
            replied(4, TextPart(text="Done."), end=END),
            event(5, "run_end", {"reason": "done", "detail": ""}),
        ]

    def write_trial(
        self, attempt: int, events: list[Event], run_set: str = RUN_SET
    ) -> None:
        folder = self.folder(attempt, run_set)
        export = folder / EXPORTED_EVENTS
        export.parent.mkdir(parents=True, exist_ok=True)
        lines = (canonical_json(to_plain(one)) for one in events)
        export.write_text("".join(f"{line}\n" for line in lines))
        output = folder / CHECK_OUTPUT
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(f"FAILED: attempt {attempt} left port 80\n")

    def parts(self) -> LoopParts:
        return LoopParts(
            rollout=self.rollout,
            configs=self.configs,
            settings_file=self.settings,
            place=self.place,
            models=self.models,
            # The bench prints where the loop does, as on the command line.
            bench=dataclasses.replace(
                self.bench.parts(), out=self.out, errors=self.errors
            ),
            clock=self.bench.clock,
            ids=self.ids,
            revision="5" * 40,
            ask=None,
            read_log=no_log,
            out=self.out,
            errors=self.errors,
        )

    def rows(self) -> list[RolloutRow]:
        found = asyncio.run(self.rollout.rows())
        assert not isinstance(found, Failure)
        return list(found)

    def lines(self) -> list[str]:
        return self.out.getvalue().splitlines()

    def said(self) -> str:
        return self.errors.getvalue()

    def failures(
        self, failure_type: str | None = None, untagged: bool = False, config: str = ""
    ) -> int:
        self.out.truncate(0)
        self.out.seek(0)
        parts = self.parts()
        named = config or None
        return asyncio.run(list_failures(parts, failure_type, untagged, named))

    def tag(self, attempt: int, failure_type: str) -> int:
        return asyncio.run(tag_case(self.parts(), self.case(attempt), failure_type))


@pytest.fixture
def loop(tmp_path: Path) -> Loop:
    return Loop(tmp_path)


# Listing.


def test_each_failed_dev_trial_is_one_case(loop: Loop) -> None:
    assert loop.failures() == 0
    lines = loop.lines()
    # Newest first: the fake runner starts each attempt a second later.
    assert [line.split("  ")[0] for line in lines] == [
        loop.case(3),
        loop.case(2),
        loop.case(1),
    ]
    first = lines[-1].split("  ")
    assert first[1:3] == ["bench", "2026-11-26"]
    assert first[3] == loop.config_id()[:12]
    assert first[4:] == ["untagged"]


def test_a_tag_names_the_type_and_the_filters_choose_by_it(loop: Loop) -> None:
    assert loop.tag(1, "read-before-write") == 0
    assert loop.tag(2, "made-up-other") == 0
    assert loop.tag(2, "read-before-write") == 0
    assert loop.failures("read-before-write") == 0
    assert [line.split("  ")[0] for line in loop.lines()] == [
        loop.case(2),
        loop.case(1),
    ]
    assert loop.failures(untagged=True) == 0
    assert [line.split("  ")[0] for line in loop.lines()] == [loop.case(3)]


def test_the_config_filter_takes_a_start_or_the_whole_id(loop: Loop) -> None:
    whole = loop.config_id()
    for named in (whole[:8], whole):
        assert loop.failures(config=named) == 0
        assert len(loop.lines()) == 3
    assert loop.failures(config="0" * 12) == 0
    assert loop.lines() == []
    # More than the line shows must still be the start of the whole id.
    assert loop.failures(config=whole[:12] + "z") == 0
    assert loop.lines() == []


def test_a_run_that_read_outside_text_is_marked(loop: Loop) -> None:
    events = loop.run_of(2)
    events[2] = event(
        3,
        "tool_result",
        {"call_id": "c1", "text": CANARY, "is_error": False, "tainted": True},
    )
    loop.write_trial(2, events)
    assert loop.failures() == 0
    marked = [line for line in loop.lines() if line.endswith("from outside")]
    assert [line.split("  ")[0] for line in marked] == [loop.case(2)]


def test_a_run_set_of_another_harness_is_not_read(loop: Loop) -> None:
    # A baseline harness saves no events, so its failed trials are no cases.
    loose = run_loose(
        loop.bench.parts(),
        "made-up-other",
        "terminus-2",
        (),
        loop.bench.baseline,
        "",
        GATE,
    )
    assert asyncio.run(loose) == 0
    assert loop.failures() == 0
    assert len(loop.lines()) == 3


def test_a_trial_with_no_export_stops_the_listing(loop: Loop) -> None:
    (loop.folder(2) / EXPORTED_EVENTS).unlink()
    assert loop.failures() == 1
    assert "could not be read" in loop.said()


# One case.


def test_a_case_is_printed_as_its_packet(loop: Loop) -> None:
    assert asyncio.run(show_case(loop.parts(), loop.case(2))) == 0
    shown = json.loads(loop.out.getvalue())
    assert shown["case"] == loop.case(2)
    assert shown["steps"][0]["reply"] == "Attempt 2."
    assert shown["verdict"] == {"output": "FAILED: attempt 2 left port 80\n"}


RULE = "Rule: The made-up port should be 8080."


def rules_file(root: Path, task: str) -> Path:
    return root / "bench" / "tasks" / task / RULES_FILE


def test_after_outside_text_a_case_shows_only_its_check_s_rule_lines(
    loop: Loop,
) -> None:
    rules_file(loop.bench.root, loop.failing).write_text(f"{RULE}\n")
    events = loop.run_of(2)
    events[2] = event(
        3, "tool_result", {"call_id": "c1", "text": CANARY, "outside": True}
    )
    loop.write_trial(2, events)
    (loop.folder(2) / CHECK_OUTPUT).write_text(f"{RULE}\nIt is {CANARY}.\n")
    assert asyncio.run(show_case(loop.parts(), loop.case(2))) == 0
    shown = json.loads(loop.out.getvalue())
    assert shown["verdict"] == {"output": f"{RULE}\n{LINES_LEFT_OUT}"}
    assert CANARY not in loop.out.getvalue()


def test_the_bench_and_the_packet_mark_a_rule_line_alike() -> None:
    # Each keeps its own copy, since neither may import the other: the
    # bench's task rules hold checks to the prefix the packet shows.
    assert bench.RULE_PREFIX == core.RULE_PREFIX


def test_a_task_s_rules_are_the_lines_of_its_rules_file_with_the_prefix(
    tmp_path: Path,
) -> None:
    path = rules_file(tmp_path, "made-up")
    path.parent.mkdir(parents=True)
    path.write_text(f"  {RULE}  \nA note for whoever edits the task.\n\n")
    assert check_rules(tmp_path, "made-up") == frozenset({RULE})
    # A task with no rules file, such as a retired one, has no rules.
    assert check_rules(tmp_path, "retired") == frozenset()


@pytest.mark.parametrize("linked", ["file", "folder"])
def test_a_rules_file_reached_through_a_link_is_refused(
    tmp_path: Path, linked: str
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "rules.txt").write_text(f"{RULE}\n")
    path = rules_file(tmp_path, "made-up")
    if linked == "file":
        path.parent.mkdir(parents=True)
        path.symlink_to(elsewhere / "rules.txt")
    else:
        path.parent.parent.mkdir(parents=True)
        path.parent.symlink_to(elsewhere)
    found = check_rules(tmp_path, "made-up")
    assert isinstance(found, Failure)
    assert found.message == "The rules file of made-up is reached through a link."


def test_an_unreadable_rules_file_stops_the_listing(tmp_path: Path) -> None:
    # A folder where the file should be cannot be read as one.
    rules_file(tmp_path, "made-up").mkdir(parents=True)
    found = check_rules(tmp_path, "made-up")
    assert isinstance(found, Failure)
    assert found.message.startswith("The rules file of made-up could not be read:")


def test_a_missing_check_output_is_none_and_an_unreadable_one_stops(
    loop: Loop,
) -> None:
    output = loop.folder(2) / CHECK_OUTPUT
    output.unlink()
    assert asyncio.run(show_case(loop.parts(), loop.case(2))) == 0
    assert json.loads(loop.out.getvalue())["verdict"] is None
    # A folder where the file should be cannot be read as one.
    output.mkdir()
    assert asyncio.run(show_case(loop.parts(), loop.case(2))) == 1
    assert "could not be read" in loop.said()


def test_an_unknown_case_is_refused(loop: Loop) -> None:
    assert asyncio.run(show_case(loop.parts(), "f" * 16)) == 1
    assert loop.said() == f"There is no failure case {'f' * 16!r}.\n"
    assert asyncio.run(tag_case(loop.parts(), "f" * 16, "made-up")) == 1
    assert loop.rows() == []


def test_a_type_the_rows_refuse_writes_nothing(loop: Loop) -> None:
    assert loop.tag(1, "Not A Type") == 1
    assert "failure type" in loop.said()
    assert loop.rows() == []


# Sources.


def test_a_held_out_task_made_from_a_case_keeps_it_from_the_proposer(
    loop: Loop,
) -> None:
    task = loop.held_out()[0]
    made = record_source(loop.parts(), task, [loop.case(1)])
    assert asyncio.run(made) == 0
    (row,) = loop.rows()
    assert isinstance(row, SourceRow)
    assert (row.body.task, row.body.cases, row.by) == (task, (loop.case(1),), "command")
    assert asyncio.run(show_case(loop.parts(), loop.case(1))) == 0
    assert loop.lines()[-1] == (
        "The proposer never sees this case: it is a held-out source."
    )
    assert loop.failures() == 0
    assert loop.lines()[-1].endswith("held-out source")


def test_a_dev_task_made_from_a_case_leaves_it_to_the_proposer(loop: Loop) -> None:
    made = record_source(loop.parts(), loop.dev()[1], [loop.case(1)])
    assert asyncio.run(made) == 0
    assert loop.failures() == 0
    assert not loop.lines()[-1].endswith("held-out source")


def test_a_source_of_an_unknown_task_or_case_is_refused(loop: Loop) -> None:
    unknown_task = record_source(loop.parts(), "no-such-task", [loop.case(1)])
    assert asyncio.run(unknown_task) == 1
    unknown_case = record_source(loop.parts(), loop.dev()[1], ["f" * 16])
    assert asyncio.run(unknown_case) == 1
    assert loop.said().splitlines() == [
        "There is no bench task named 'no-such-task'.",
        f"There is no failure case {'f' * 16!r}.",
    ]
    assert loop.rows() == []


# The brief.


def test_a_brief_holds_the_types_cases_that_no_task_was_made_from(
    loop: Loop,
) -> None:
    for attempt in (1, 2, 3):
        assert loop.tag(attempt, "read-before-write") == 0
    made = record_source(loop.parts(), loop.dev()[1], [loop.case(3)])
    assert asyncio.run(made) == 0
    loop.out.truncate(0)
    loop.out.seek(0)
    assert asyncio.run(brief_type(loop.parts(), "read-before-write")) == 0
    printed = loop.out.getvalue()
    assert printed.count('"case":') == 2
    assert loop.case(3) not in printed
    tags = [row for row in loop.rows() if isinstance(row, TagRow)]
    assert len(tags) == 3


def test_a_brief_of_a_type_with_nothing_left_is_refused(loop: Loop) -> None:
    assert asyncio.run(brief_type(loop.parts(), "made-up-none")) == 1
    assert loop.said() == "No case of the type 'made-up-none' is left.\n"


# The command line.


def test_loop_failures_runs_from_the_command_line_and_makes_no_store(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    settings = settings_file(tmp_path)
    assert main(["--config", str(settings), "loop", "failures"]) == 0
    assert capsys.readouterr() == ("", "")
    assert [p.name for p in (tmp_path / "home").iterdir()] == ["lamplighter-bench"]


def test_the_held_out_run_sets_are_named_and_only_they(loop: Loop) -> None:
    bench = loop.bench
    sides = (bench.baseline, bench.candidate)
    plan = plan_experiment(
        bench.parts(), "made-up", bench.baseline, sides, "held_out", ""
    )
    assert asyncio.run(plan) == 0
    assert asyncio.run(run_experiment(bench.parts(), "made-up", bench.baseline)) == 0
    ledger = asyncio.run(bench.ledger.rows())
    assert not isinstance(ledger, Failure)
    held_out = {
        str(row.body.run_set["run_set"])
        for row in ledger
        if isinstance(row, RunSetRow) and row.body.run_set["split"] == "held_out"
    }
    known = asyncio.run(read_known(loop.parts()))
    assert not isinstance(known, str)
    assert len(held_out) == 2
    assert known.held_out_run_sets == held_out
    assert RUN_SET not in known.held_out_run_sets


def test_a_held_out_run_set_is_never_opened(loop: Loop) -> None:
    bench = loop.bench
    bench.passes = lambda job, task, n: False
    sides = (bench.baseline, bench.candidate)
    plan = plan_experiment(
        bench.parts(), "made-up", bench.baseline, sides, "held_out", ""
    )
    assert asyncio.run(plan) == 0
    assert asyncio.run(run_experiment(bench.parts(), "made-up", bench.baseline)) == 0
    opened: list[str] = []
    trials = bench.jobs.trials

    async def noted(run_set: str) -> Sequence[TrialFacts] | Failure:
        opened.append(run_set)
        return await trials(run_set)

    bench.jobs.trials = noted  # type: ignore[method-assign]  # to see each run set read
    assert loop.failures() == 0
    assert opened == [RUN_SET]
    assert len(loop.lines()) == 3
