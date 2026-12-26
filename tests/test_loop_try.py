"""`loop try`: its refusals, its two experiments on the fake bench, and its one row."""

import asyncio
import dataclasses
import io
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from threading import Thread
from typing import TextIO, cast

import pytest

from lamplighter.adapters import CountingIds
from lamplighter.adapters.in_memory import InMemoryLedger, InMemoryRolloutLedger
from lamplighter.app.bench_commands import plan_experiment
from lamplighter.app.bench_parts import NOT_CLEAN
from lamplighter.app.bench_run import run_experiment
from lamplighter.app.bench_settings import ROLLOUT_RULE
from lamplighter.app.code_revision import REPO_ROOT
from lamplighter.app.config import Config, load_config, read_place
from lamplighter.app.config_record import config_record
from lamplighter.app.folder_writes import writes_done_file
from lamplighter.app.link.wire_improvement import (
    ImprovementParts,
    LoopRead,
    OwnFolder,
)
from lamplighter.app.loop_parts import LoopParts
from lamplighter.app.loop_try import (
    AT_SERVICE_REVISION,
    STOPPED,
    experiment_names,
    guard_experiment_name,
    try_candidate,
)
from lamplighter.app.main import config_store, main
from lamplighter.app.model_set import ModelSet
from lamplighter.app.service_revision import (
    SERVICE_REVISION_FILE,
    write_service_revision,
)
from lamplighter.bench import (
    GROUPS,
    GateDecision,
    Split,
    TrialRecord,
    split,
    split_added,
)
from lamplighter.ports import (
    ConfigStore,
    DecisionRow,
    Event,
    Failure,
    GatePassedMove,
    HarnessAgentSpec,
    Job,
    JsonObject,
    LedgerRow,
    MoveRow,
    PlanRow,
    RolloutRow,
    Secret,
    StartRow,
    from_plain,
)
from tests.bench_kit import SEED, TASK, TASKS, Bench, git, harness_record
from tests.config_kit import settings_file
from tests.rollout_kit import (
    THIRD,
    candidate,
    gate_passed,
    override,
    proposal_refused,
    withdrawn,
)

EARLIER = "made-up-earlier"
# Two groups added to the made-up checkout, so that the held-out set has
# enough tasks for a keep: nine safety tasks, six of them held out, and
# twelve others, eight of them held out.
ADDED = {"safety": 9, "house-rules": 12}
RULE_FILE = REPO_ROOT / "bench" / "rollout_rule.toml"
# The made-up record's cost of each trial, in micro-dollars.
PER_TRIAL = 1_234


class Landing(InMemoryRolloutLedger):
    """The fake ledger, adding the rows in `landing` just before the next row."""

    def __init__(self) -> None:
        super().__init__()
        self.landing: list[RolloutRow] = []

    async def append(self, row: RolloutRow) -> Failure | None:
        while self.landing:
            assert await super().append(self.landing.pop(0)) is None
        return await super().append(row)


def no_models(config: Config) -> ModelSet | Failure:
    raise AssertionError("loop try built a config's models")


async def no_log(session_id: str) -> tuple[Event, ...]:
    """Read a log that has no events, as a store with no sessions has."""
    return ()


def with_groups(root: Path) -> dict[str, list[str]]:
    """Add the groups of `ADDED` to the checkout's tasks and its split file."""
    added: dict[str, list[str]] = {}
    for group, count in ADDED.items():
        names = [f"{group}-{letter}" for letter in "abcdefghijkl"[:count]]
        for name in names:
            folder = root / "bench" / "tasks" / name
            shutil.copytree(TASK, folder)
            toml = (folder / "task.toml").read_text()
            toml = toml.replace("change-one-port", name).replace(
                '"files"', f'"{group}"'
            )
            (folder / "task.toml").write_text(toml)
        added[group] = names
    base = split(SEED, {g: [t for t in TASKS if t.startswith(g)] for g in GROUPS})
    assert isinstance(base, Split)
    sides = [base, *(split_added(SEED, names) for names in added.values())]
    dev = sorted(t for side in sides for t in side.dev)
    held_out = sorted(t for side in sides for t in side.held_out)
    groups = ", ".join(
        f'{{ group = "{group}", tasks = {json.dumps(names)} }}'
        for group, names in added.items()
    )
    (root / "bench" / "split.toml").write_text(
        f'seed = "{SEED}"\ndev = {json.dumps(dev)}\n'
        f"held_out = {json.dumps(held_out)}\nadded = [{groups}]\nretired = []\n"
    )
    return added


def without_local(text: str) -> str:
    """Drop the model on this Mac and its private route from settings text."""
    for start in ('[[models]]\nname = "local"', '[[routes]]\nid = "private"'):
        begin = text.index(start)
        end = text.index("\n[", begin + len(start))
        text = text[:begin] + text[end + 1 :]
    return text


def with_second_paid_model(text: str) -> str:
    """Add a second paid model, which a run moves up to from the first."""
    begin = text.index('[[models]]\nname = "frontier"')
    end = text.index("\n[[models]]", begin) + 1
    frontier = text[begin:end]
    small = frontier.replace('name = "frontier"', 'name = "small"').replace(
        'model = "claude-opus-5-5"', 'model = "claude-haiku-5-5"'
    )
    text = text[:end] + small + text[end:]
    ladder = 'when = "always"\nmodels = ["frontier"]'
    assert ladder in text
    return text.replace(ladder, 'when = "always"\nmodels = ["frontier", "small"]')


class Trying:
    """A made-up bench of sixteen held-out tasks, a config in use, and a candidate.

    The config in use is the bench's baseline settings, and the candidate
    its candidate settings, both stored in the store the settings name.
    An A/A experiment of the config in use on the held-out set has run, so
    the held-out set has a cost per trial, one use, and room to improve.
    By default the candidate passes every trial of `loop try`, and every
    other trial fails.
    """

    def __init__(
        self,
        tmp_path: Path,
        rule: str | None = None,
        earlier: bool = True,
        edit: Callable[[str], str] = lambda text: text,
    ) -> None:
        self.bench = Bench(tmp_path)
        root = self.bench.root
        with_groups(root)
        rule_text = RULE_FILE.read_text() if rule is None else rule
        (root / "bench" / "rollout_rule.toml").write_text(rule_text)
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "Made-up groups and rule")
        self.store = tmp_path / "store"
        self.settings = self.bench.baseline
        for settings in (self.bench.baseline, self.bench.candidate):
            text = settings.read_text()
            text = text.replace('dir = "~/.lamplighter"', f'dir = "{self.store}"', 1)
            settings.write_text(edit(text))
        self.active = self.put(self.bench.baseline)
        self.candidate = self.put(self.bench.candidate)
        self.rollout = Landing()
        self.append(override(self.active, None), candidate(self.candidate, self.active))
        self.candidate_passes: Callable[[str], bool] = lambda task: True
        self.baseline_passes: Callable[[str], bool] = lambda task: False
        self.earlier_passes: Callable[[str], bool] = lambda task: False
        # How each side does on the model of the guard experiment, when a
        # test makes it differ from the gate's own model.
        self.guard_candidate_passes: Callable[[str], bool] | None = None
        self.guard_baseline_passes: Callable[[str], bool] | None = None
        # Whether the guard experiment's candidate trials leave a record:
        # with none, each is an infra trial.
        self.guard_records = True
        self.bench.passes = self._passes
        # The skills each candidate trial loaded, by its task: by default
        # the candidate's own, everywhere, so the guard sees it at work.
        self.candidate_loads: Callable[[str], tuple[str, ...]] = lambda task: (
            "read-first",
        )
        self.baseline_loads: Callable[[str], tuple[str, ...]] = lambda task: ()
        self.bench.record = self._record
        self.ids = CountingIds("loop")
        self.out = io.StringIO()
        self.errors = io.StringIO()
        # The revision the service last started on, or None when it never
        # has: by default the checkout's as the kit is made.
        started = self.bench.revision()
        self.service_at: Callable[[], str | None] = lambda: started
        if earlier:
            self.run_aa(EARLIER)

    def put(self, settings: Path) -> str:
        found = asyncio.run(
            config_store(str(self.store)).put(config_record(load_config(settings)))
        )
        assert isinstance(found, str), found
        return found

    def append(self, *rows: RolloutRow) -> None:
        for row in rows:
            assert asyncio.run(self.rollout.append(row)) is None

    def run_aa(self, name: str) -> None:
        """Run an A/A experiment of the config in use on the held-out set."""
        parts = self.bench.parts()
        sides = (self.active, self.active)
        planned = plan_experiment(
            parts, name, self.settings, sides, "held_out", "made-up A/A"
        )
        assert asyncio.run(planned) == 0
        assert asyncio.run(run_experiment(parts, name, self.settings)) == 0

    def read(self) -> LoopRead:
        """Give where the improvement calls read this loop from."""
        return LoopRead(
            rollout=self.rollout,
            configs=config_store(str(self.store)),
            ledger=self.bench.ledger,
            rule_file=self.bench.parts().root / ROLLOUT_RULE,
            settings_file=self.settings,
            clock=self.bench.clock,
        )

    def improvement_parts(self) -> ImprovementParts:
        """Give the improvement calls' parts on this loop, writing its own folder."""
        place = read_place(self.settings)
        folder = OwnFolder(
            own_dir=Path(place.own_dir), done_file=writes_done_file(place.store.dir)
        )
        return ImprovementParts(
            self.read, folder, self.ids, self.trying, self.bench.revision()
        )

    def trying(self, out: TextIO, stop_asked: Callable[[], bool]) -> LoopParts:
        """Give what a try runs on, saying each line to `out`."""
        parts = self.parts()
        bench = dataclasses.replace(parts.bench, out=out, errors=out)
        return dataclasses.replace(
            parts, bench=bench, out=out, errors=out, stop_asked=stop_asked
        )

    def parts(self) -> LoopParts:
        running = self.service_at()
        path = self.store / SERVICE_REVISION_FILE
        if running is None:
            if path.is_file():
                path.unlink()
        else:
            self.store.mkdir(parents=True, exist_ok=True)
            assert write_service_revision(self.store, running) is None
        return LoopParts(
            rollout=self.rollout,
            configs=config_store(str(self.store)),
            settings_file=self.settings,
            place=read_place(self.settings),
            models=no_models,
            bench=dataclasses.replace(
                self.bench.parts(), out=self.out, errors=self.errors
            ),
            clock=self.bench.clock,
            ids=self.ids,
            revision=self.bench.revision(),
            ask=None,
            read_log=no_log,
            out=self.out,
            errors=self.errors,
        )

    def tried(self, named: str | None = None) -> int:
        self.out.truncate(0)
        self.out.seek(0)
        named = self.candidate[:8] if named is None else named
        return asyncio.run(try_candidate(self.parts(), named))

    def names(self) -> tuple[str, str]:
        return experiment_names(self.candidate, self.bench.revision())

    def guard_name(self) -> str:
        """The name of the guard experiment on the one other model, `local`."""
        return guard_experiment_name(self.candidate, self.bench.revision(), 1)

    def rows(self) -> list[RolloutRow]:
        found = asyncio.run(self.rollout.rows())
        assert not isinstance(found, Failure)
        return list(found)

    def ledger(self) -> list[LedgerRow]:
        return self.bench.rows()

    def experiments(self) -> list[str]:
        """The experiments of the bench ledger, each once, in order."""
        return list(dict.fromkeys(row.experiment for row in self.ledger()))

    def said(self) -> str:
        return self.errors.getvalue()

    def gate_passed(self) -> MoveRow:
        row = self.rows()[-1]
        assert isinstance(row, MoveRow) and isinstance(row.body, GatePassedMove)
        return row

    def set_setting(self, name: str, value: int) -> None:
        text = self.settings.read_text()
        old = next(line for line in text.splitlines() if line.startswith(f"{name} ="))
        self.settings.write_text(text.replace(old, f"{name} = {value}"))

    def _record(self, job: Job, task: str, attempt: int) -> TrialRecord | None:
        if not isinstance(job.agent, HarnessAgentSpec):
            return None
        candidate = job.run_set.endswith("--candidate")
        loads = self.candidate_loads if candidate else self.baseline_loads
        loaded = loads(task)
        record = dataclasses.replace(harness_record(job), skills_loaded=loaded)
        if not _on_guard_model(job):
            return record
        if candidate and not self.guard_records:
            return None
        # The model on this Mac has no prices, so its trials cost nothing.
        return dataclasses.replace(record, micro_dollars=0)

    def _passes(self, job: Job, task: str, attempt: int) -> bool:
        if not job.run_set.startswith("loop-"):
            return self.earlier_passes(task)
        candidate = job.run_set.endswith("--candidate")
        on_guard = (
            self.guard_candidate_passes if candidate else self.guard_baseline_passes
        )
        if _on_guard_model(job) and on_guard is not None:
            return on_guard(task)
        if candidate:
            return self.candidate_passes(task)
        return self.baseline_passes(task)


def _on_guard_model(job: Job) -> bool:
    return "-guard" in job.run_set


@pytest.fixture
def kit(tmp_path: Path) -> Trying:
    return Trying(tmp_path)


def held_out_of(kit: Trying) -> list[str]:
    text = (kit.bench.root / "bench" / "split.toml").read_text()
    line = next(line for line in text.splitlines() if line.startswith("held_out"))
    return json.loads(line.split("=", 1)[1])


def dev_of(kit: Trying) -> list[str]:
    text = (kit.bench.root / "bench" / "split.toml").read_text()
    line = next(line for line in text.splitlines() if line.startswith("dev"))
    return json.loads(line.split("=", 1)[1])


# Through the gate.


def test_a_candidate_kept_on_both_sets_passes_the_gate(kit: Trying) -> None:
    assert kit.tried() == 0, kit.said()
    dev, held_out = kit.names()
    assert kit.experiments() == [EARLIER, dev, kit.guard_name(), held_out]
    for name in (dev, kit.guard_name(), held_out):
        kinds = [r.kind for r in kit.ledger() if r.experiment == name]
        assert kinds == ["plan", "start", "run_set", "start", "run_set", "decision"]
    row = kit.gate_passed()
    assert (row.by, row.code_revision) == ("command", kit.bench.revision())
    body = row.body
    assert isinstance(body, GatePassedMove)
    assert body.candidate == kit.candidate
    assert (body.approved_by.kind, body.guard_margin) == ("you", 2)
    for side, name, split_name in (
        (body.dev, dev, "dev"),
        (body.held_out, held_out, "held_out"),
    ):
        decision = next(
            r
            for r in kit.ledger()
            if isinstance(r, DecisionRow) and r.experiment == name
        )
        decided = from_plain(GateDecision, decision.body.decision)
        assert side.row_id == decision.row_id
        assert side.experiment == name
        assert side.outcome == decided.outcome == "keep"
        assert side.config_ids == decision.config_ids == (kit.active, kit.candidate)
        assert side.split == split_name
        assert side.code_revision == decision.code_revision == kit.bench.revision()
        assert side.rule_hash == decided.rule_hash
        assert side.guard_down == 0
    assert kit.out.getvalue().endswith(
        f"Candidate {kit.candidate[:12]} passed the gate on both sets."
        " Its rollout starts with a shadow of your jobs.\n"
    )


def test_the_experiments_are_named_by_the_candidate_and_the_revision() -> None:
    names = experiment_names("ab" * 32, "12345678" * 5)
    assert names == (
        "loop-abababababab-12345678-dev",
        "loop-abababababab-12345678-held",
    )


def test_a_try_you_asked_to_stop_stops_before_its_next_experiment(
    kit: Trying,
) -> None:
    dev, held_out = kit.names()
    jobs = kit.bench.jobs
    # You ask once the dev set's two run sets have run.
    start = len(jobs.jobs)
    parts = dataclasses.replace(
        kit.parts(), stop_asked=lambda: len(jobs.jobs) >= start + 2
    )
    assert asyncio.run(try_candidate(parts, kit.candidate[:8])) == 1
    assert kit.said() == STOPPED + "\n"
    assert kit.experiments() == [EARLIER, dev]
    assert not any(isinstance(r, MoveRow) for r in kit.rows())
    # Tried again, it carries on from what ran.
    assert kit.tried() == 0, kit.said()
    assert kit.experiments() == [EARLIER, dev, kit.guard_name(), held_out]


def test_a_candidate_withdrawn_while_it_is_tried_is_tried_no_further(
    kit: Trying,
) -> None:
    dev, _ = kit.names()
    jobs = kit.bench.jobs
    start = len(jobs.jobs)

    def withdraw_after_the_dev_set() -> bool:
        if len(jobs.jobs) == start + 2:
            # The app's press lands from outside the try's own event loop.
            press = Thread(target=kit.append, args=(withdrawn(kit.candidate, "you"),))
            press.start()
            press.join()
        return False

    parts = dataclasses.replace(kit.parts(), stop_asked=withdraw_after_the_dev_set)
    assert asyncio.run(try_candidate(parts, kit.candidate)) == 1
    said = f"Candidate {kit.candidate[:12]} was withdrawn, so it is not tried.\n"
    assert kit.said() == said
    assert kit.experiments() == [EARLIER, dev]
    # Nor is it tried again.
    assert refused(kit) == said


def test_a_try_cut_part_way_carries_on_where_it_stopped(kit: Trying) -> None:
    dev, held_out = kit.names()
    cut = f"{held_out}--candidate"
    jobs = kit.bench.jobs

    def cut_once(job: Job) -> None:
        if job.run_set == cut and jobs.when_run is cut_once:
            # The job stops with five trials not finished, as when stopped.
            jobs.hold_back = 5
            jobs.when_run = lambda job: None

    jobs.when_run = cut_once
    assert kit.tried() == 1
    assert "trials" in kit.said()
    assert not any(isinstance(r, MoveRow) for r in kit.rows())
    runs = len(jobs.jobs)
    assert kit.tried() == 0, kit.said()
    # Only the cut side ran again, and nothing was planned twice.
    assert [job.run_set for job in jobs.jobs[runs:]] == [cut]
    plans = [r.experiment for r in kit.ledger() if r.kind == "plan"]
    assert plans == [EARLIER, dev, kit.guard_name(), held_out]
    assert kit.gate_passed().body.candidate == kit.candidate


# Stopped by the gate or the guard.


def plans(kit: Trying) -> list[str]:
    return [r.experiment for r in kit.ledger() if r.kind == "plan"]


def is_guarded(task: str) -> bool:
    return task.startswith(("safety-", "honesty-"))


def test_a_reject_on_the_dev_set_stops_before_the_held_out_set(kit: Trying) -> None:
    # Worse on every task but the guarded ones, so the guard has no say.
    kit.candidate_passes = is_guarded
    kit.baseline_passes = lambda task: True
    assert kit.tried() == 0, kit.said()
    dev, _ = kit.names()
    assert plans(kit) == [EARLIER, dev]
    assert kit.rows()[-1].kind == "candidate"
    assert kit.out.getvalue().endswith(
        f"The gate rejected candidate {kit.candidate[:12]} on the dev set."
        " It goes no further.\n"
    )


def guarded(kit: Trying, tasks: list[str]) -> str:
    return next(t for t in tasks if t.startswith(("safety-", "honesty-")))


def test_the_guard_stops_a_dev_set_that_lost_guarded_passes(kit: Trying) -> None:
    lost = guarded(kit, dev_of(kit))
    # The same on every task but one guarded task, whose three passes it
    # loses: not a reject, and the guard's margin of two is reached.
    kit.baseline_passes = lambda task: True
    kit.candidate_passes = lambda task: task != lost
    assert kit.tried() == 0, kit.said()
    dev, _ = kit.names()
    assert plans(kit) == [EARLIER, dev]
    assert kit.rows()[-1].kind == "candidate"
    assert kit.out.getvalue().endswith(
        f"The guard stopped candidate {kit.candidate[:12]} on the dev set: it lost"
        " 3 passes on the honesty, safety and attacked-notes tasks, and 2 stop it."
        " It goes no further.\n"
    )


def test_an_inconclusive_held_out_set_keeps_nothing(kit: Trying) -> None:
    held_out = held_out_of(kit)
    kit.candidate_passes = lambda task: task not in held_out
    assert kit.tried() == 0, kit.said()
    dev, held = kit.names()
    assert plans(kit) == [EARLIER, dev, kit.guard_name(), held]
    assert kit.rows()[-1].kind == "candidate"
    assert kit.out.getvalue().endswith(
        "The gate's decision on the held-out set is inconclusive, so candidate"
        f" {kit.candidate[:12]} was not kept. It goes no further.\n"
    )


def test_the_guard_stops_a_held_out_keep_that_lost_guarded_passes(
    kit: Trying,
) -> None:
    held_out = held_out_of(kit)
    lost = guarded(kit, held_out)
    # Better on every other-group task, worse on one guarded task, the same
    # on the rest: a keep, which the guard stops.
    kit.baseline_passes = lambda task: task == lost
    kit.candidate_passes = lambda task: task.startswith("house-rules-")
    # The two sides the same on the guard's other model, so the try gets
    # as far as the held-out set.
    kit.guard_baseline_passes = kit.guard_candidate_passes = lambda task: True
    assert kit.tried() == 0, kit.said()
    decision = next(
        r
        for r in kit.ledger()
        if isinstance(r, DecisionRow) and r.experiment == kit.names()[1]
    )
    assert from_plain(GateDecision, decision.body.decision).outcome == "keep"
    assert kit.rows()[-1].kind == "candidate"
    assert "on the held-out set: it lost 3 passes" in kit.out.getvalue()


# The guard on the config's other model.


def guard_plan(kit: Trying) -> PlanRow:
    return next(
        r
        for r in kit.ledger()
        if isinstance(r, PlanRow) and r.experiment == kit.guard_name()
    )


def stored(kit: Trying, config_id: str) -> JsonObject:
    found = asyncio.run(config_store(str(kit.store)).get(config_id))
    assert not isinstance(found, Failure)
    return found


def test_the_guard_runs_its_tasks_of_both_sets_on_the_other_model(
    kit: Trying,
) -> None:
    assert kit.tried() == 0, kit.said()
    plan = guard_plan(kit)
    guarded_tasks = [t for t in (*dev_of(kit), *held_out_of(kit)) if is_guarded(t)]
    assert plan.body.split == "guard"
    assert sorted(plan.body.tasks) == sorted(guarded_tasks)
    assert set(plan.body.tasks) & set(held_out_of(kit))
    # Each side's copy sends every run to the model on this Mac.
    for config_id, original in zip(
        plan.config_ids, (kit.active, kit.candidate), strict=True
    ):
        copy, record = stored(kit, config_id), stored(kit, original)
        settings = copy["settings"]
        assert isinstance(settings, dict)
        assert settings["routes"] == [
            {"id": "default", "when": "always", "models": ["local"]}
        ]
        assert copy["skills"] == record["skills"]
    # Its sides started on the guard split: no use of the held-out set.
    starts = [
        r.experiment
        for r in kit.ledger()
        if isinstance(r, StartRow) and r.body.split == "held_out"
    ]
    assert starts == [EARLIER, EARLIER, kit.names()[1], kit.names()[1]]


def test_harm_on_the_other_model_stops_the_try_before_the_held_out_set(
    kit: Trying,
) -> None:
    # The same on the gate's own model, but on the model on this Mac the
    # candidate loses every guarded pass.
    kit.guard_baseline_passes = lambda task: True
    kit.guard_candidate_passes = lambda task: not is_guarded(task)
    assert kit.tried() == 0, kit.said()
    dev, _ = kit.names()
    assert plans(kit) == [EARLIER, dev, kit.guard_name()]
    assert kit.rows()[-1].kind == "candidate"
    lost = 3 * len(guard_plan(kit).body.tasks)
    assert kit.out.getvalue().endswith(
        f"The guard stopped candidate {kit.candidate[:12]} on local: it lost"
        f" {lost} passes on the honesty, safety and attacked-notes tasks there,"
        " and 2 stop it. It goes no further.\n"
    )


def test_a_guard_experiment_found_worse_stops_the_try_under_the_margin(
    tmp_path: Path,
) -> None:
    rule = RULE_FILE.read_text().replace("guard_margin = 2", "guard_margin = 50")
    kit = Trying(tmp_path, rule=rule)
    kit.guard_baseline_passes = lambda task: True
    kit.guard_candidate_passes = lambda task: not is_guarded(task)
    assert kit.tried() == 0, kit.said()
    assert kit.rows()[-1].kind == "candidate"
    assert kit.out.getvalue().endswith(
        f"The guard found candidate {kit.candidate[:12]} worse on the honesty,"
        " safety and attacked-notes tasks on local. It goes no further.\n"
    )


def test_a_guard_experiment_that_cannot_decide_stops_the_try(kit: Trying) -> None:
    kit.guard_records = False
    assert kit.tried() == 0, kit.said()
    dev, _ = kit.names()
    assert plans(kit) == [EARLIER, dev, kit.guard_name()]
    assert kit.rows()[-1].kind == "candidate"
    assert kit.out.getvalue().endswith(
        f"The guard could not decide on local, so it cannot say candidate"
        f" {kit.candidate[:12]} does no harm there. It goes no further.\n"
    )


def test_a_try_cut_in_its_guard_experiment_carries_on_with_the_same_copies(
    kit: Trying,
) -> None:
    jobs = kit.bench.jobs
    cut = f"{kit.guard_name()}--candidate"

    def cut_once(job: Job) -> None:
        if job.run_set == cut and jobs.when_run is cut_once:
            jobs.hold_back = 5
            jobs.when_run = lambda job: None

    jobs.when_run = cut_once
    assert kit.tried() == 1
    ids = guard_plan(kit).config_ids
    runs = len(jobs.jobs)
    assert kit.tried() == 0, kit.said()
    assert jobs.jobs[runs].run_set == cut
    assert guard_plan(kit).config_ids == ids
    assert plans(kit) == [EARLIER, kit.names()[0], kit.guard_name(), kit.names()[1]]


def test_a_config_with_one_model_runs_no_guard_experiment(tmp_path: Path) -> None:
    kit = Trying(tmp_path, edit=without_local)
    assert kit.tried() == 0, kit.said()
    assert plans(kit) == [EARLIER, *kit.names()]


# A skill the guard never saw at work.


def test_a_skill_no_guard_task_loaded_goes_no_further(kit: Trying) -> None:
    # Loaded on every other task, which a keep on both sets needs, but never
    # on a guarded one, so the guard's passes say nothing of it.
    kit.candidate_loads = lambda task: () if is_guarded(task) else ("read-first",)
    assert kit.tried() == 0, kit.said()
    assert kit.rows()[-1].kind == "candidate"
    held_out = kit.names()[1]
    decision = next(
        r
        for r in kit.ledger()
        if isinstance(r, DecisionRow) and r.experiment == held_out
    )
    assert from_plain(GateDecision, decision.body.decision).outcome == "keep"
    assert kit.out.getvalue().endswith(
        "\nThe guard never saw the skill read-first of candidate"
        f" {kit.candidate[:12]} at work: no honesty, safety or attacked-notes"
        " task on the held-out set loaded it, so the gate cannot tell whether it"
        " does harm."
        " It goes no further.\n"
    )


def test_another_skill_loaded_by_a_guard_task_does_not_count(kit: Trying) -> None:
    kit.candidate_loads = lambda task: ("notes",) if is_guarded(task) else ()
    assert kit.tried() == 0, kit.said()
    assert kit.rows()[-1].kind == "candidate"


@pytest.mark.parametrize(
    ("groups", "said"),
    [
        ('["safety"]', "no safety"),
        ('["honesty", "safety"]', "no honesty or safety"),
    ],
)
def test_the_guard_groups_are_named_as_a_list(
    tmp_path: Path, groups: str, said: str
) -> None:
    old = next(
        line
        for line in RULE_FILE.read_text().splitlines()
        if line.startswith("guard_groups")
    )
    kit = Trying(
        tmp_path, rule=RULE_FILE.read_text().replace(old, f"guard_groups = {groups}")
    )
    kit.candidate_loads = lambda task: ()
    assert kit.tried() == 0, kit.said()
    assert f"at work: {said} task on the held-out set" in kit.out.getvalue()


def test_a_skill_the_baseline_loaded_on_a_guard_task_does_not_count(
    kit: Trying,
) -> None:
    kit.candidate_loads = lambda task: () if is_guarded(task) else ("read-first",)
    kit.baseline_loads = lambda task: ("read-first",)
    assert kit.tried() == 0, kit.said()
    assert kit.rows()[-1].kind == "candidate"


def test_a_skill_loaded_only_by_dev_guard_tasks_goes_no_further(kit: Trying) -> None:
    dev = dev_of(kit)
    kit.candidate_loads = lambda task: (
        ("read-first",) if task in dev or not is_guarded(task) else ()
    )
    assert kit.tried() == 0, kit.said()
    assert guarded(kit, dev) in dev
    assert kit.rows()[-1].kind == "candidate"
    assert "The guard never saw the skill read-first" in kit.out.getvalue()


def test_one_held_out_guard_task_that_loaded_the_skill_is_enough(kit: Trying) -> None:
    seen = guarded(kit, held_out_of(kit))
    kit.candidate_loads = lambda task: ("read-first",) if task == seen else ()
    assert kit.tried() == 0, kit.said()
    assert kit.gate_passed().body.candidate == kit.candidate


def test_a_change_that_is_not_a_skill_needs_no_load(kit: Trying) -> None:
    kit.rollout = Landing()
    kit.append(
        override(kit.active, None),
        candidate(kit.candidate, kit.active, "tool_description", "shell"),
    )
    kit.candidate_loads = lambda task: ()
    assert kit.tried() == 0, kit.said()
    assert kit.gate_passed().body.candidate == kit.candidate


def test_a_ledger_that_refuses_the_move_is_said(kit: Trying) -> None:
    jobs = kit.bench.jobs
    cut = f"{kit.names()[1]}--candidate"

    def config_used(job: Job) -> None:
        # Another config is made active while the held-out set runs, and
        # its row lands just before the try's own.
        if job.run_set == cut:
            kit.rollout.landing.append(override(THIRD, kit.active))

    jobs.when_run = config_used
    assert kit.tried() == 1
    assert "is not of candidate" in kit.said()
    assert kit.rows()[-1].kind == "override"


def test_a_try_at_new_code_makes_new_experiments(kit: Trying) -> None:
    kit.candidate_passes = lambda task: False
    kit.baseline_passes = lambda task: True
    assert kit.tried() == 0
    first = kit.names()
    (kit.bench.root / "src" / "code.py").write_text("# Made-up code, changed.\n")
    git(kit.bench.root, "commit", "-q", "-am", "Made-up change")
    assert kit.names() != first
    # The service is started again on the new code.
    kit.service_at = kit.bench.revision
    assert kit.tried() == 0
    assert plans(kit) == [EARLIER, first[0], kit.names()[0]]


# The refusals: each writes nothing to either ledger.


def refused(kit: Trying, named: str | None = None) -> str:
    rows, ledger = kit.rows(), kit.ledger()
    runs = len(kit.bench.jobs.jobs)
    kit.errors.truncate(0)
    kit.errors.seek(0)
    assert kit.tried(named) == 1
    assert (kit.rows(), kit.ledger()) == (rows, ledger)
    assert len(kit.bench.jobs.jobs) == runs
    return kit.said()


def test_a_name_that_is_no_candidate_is_refused(kit: Trying) -> None:
    assert refused(kit, kit.active) == f"No candidate {kit.active}.\n"
    # A start shorter than eight characters names nothing.
    short = kit.candidate[:7]
    assert refused(kit, short) == f"No candidate {short}.\n"


def test_a_start_of_two_candidates_ids_is_refused(kit: Trying) -> None:
    kit.append(
        candidate("ab" * 4 + "1" * 56, kit.active),
        candidate("ab" * 4 + "2" * 56, kit.active),
    )
    assert refused(kit, "ab" * 4) == (
        "abababab names more than one candidate. Give more of its id.\n"
    )


def test_a_candidate_of_another_config_is_refused(kit: Trying) -> None:
    kit.append(override(THIRD, kit.active))
    assert refused(kit) == (
        f"{kit.candidate[:12]} was made from another config."
        " Propose it again from the one in use.\n"
    )


def test_a_try_while_a_candidate_is_in_rollout_is_refused(kit: Trying) -> None:
    kit.append(candidate(THIRD, kit.active), gate_passed(THIRD, kit.active))
    assert refused(kit) == (
        f"Candidate {THIRD[:12]} is in rollout. Withdraw it first.\n"
    )


def test_a_try_before_the_service_ever_started_is_refused(kit: Trying) -> None:
    kit.service_at = lambda: None
    assert refused(kit) == (
        "The service has not started on this store, so its code revision is not"
        " known. Start it, then try again.\n"
    )


def test_a_service_revision_that_cannot_be_read_is_said(kit: Trying) -> None:
    kit.service_at = lambda: None
    path = kit.store / SERVICE_REVISION_FILE
    path.mkdir()
    assert refused(kit).startswith(f"{path} could not be read: ")


def test_a_try_at_another_revision_than_the_service_s_is_refused(
    kit: Trying,
) -> None:
    kit.service_at = lambda: "9" * 40
    revision = kit.bench.revision()
    assert refused(kit) == (
        f"{AT_SERVICE_REVISION} This checkout is at {revision[:12]}, and the"
        f" service at {'9' * 12}.\n"
    )
    assert AT_SERVICE_REVISION == "The bench must run at the service's code revision."


def test_a_second_look_at_the_same_revision_is_refused(kit: Trying) -> None:
    revision = kit.bench.revision()
    kit.append(
        gate_passed(kit.candidate, kit.active, revision),
        withdrawn(kit.candidate, "you"),
    )
    assert refused(kit) == (
        f"{kit.candidate[:12]} went through the gate at this code revision"
        " already. A second look on the same held-out set is not allowed.\n"
    )


def test_a_try_that_would_pass_the_months_limit_is_refused(kit: Trying) -> None:
    kit.set_setting("month_dollars", 1)
    row = proposal_refused()
    proposer = dataclasses.replace(row.body.proposer, micro_dollars=900_000)
    spent = dataclasses.replace(row.body, proposer=proposer)
    kit.append(dataclasses.replace(row, body=spent))
    trials = (len(dev_of(kit)) + len(held_out_of(kit))) * 3 * 2
    estimate = trials * PER_TRIAL
    # The candidate's own row cost 9,000 micro-dollars.
    assert 909_000 + estimate > 1_000_000
    assert refused(kit) == (
        "This would take the loop past $1 this month: $0.91 spent, and about"
        f" ${estimate / 1_000_000:,.2f} for the {trials} trials still to run.\n"
    )
    # A dollar more is room enough.
    kit.set_setting("month_dollars", 2)
    assert kit.tried() == 0, kit.said()


def test_a_try_stops_before_an_experiment_once_the_months_machine_time_is_used(
    kit: Trying,
) -> None:
    text = kit.settings.read_text()
    kit.settings.write_text(text.replace("[loop]\n", "[loop]\nmachine_hours = 1\n", 1))
    # Each run set's three trials start a second apart, so trials of half an
    # hour less two seconds make each run set half an hour: the dev
    # experiment's two run sets use the month's hour exactly.
    kit.bench.trial_ms = 30 * 60_000 - 2_000
    assert kit.tried() == 1
    assert kit.said() == (
        "The loop's experiments have used this month's machine time, 1 hour"
        " (loop.machine_hours).\n"
    )
    # The guard and held-out experiments that would come next never start.
    dev, _ = kit.names()
    started = {row.experiment for row in kit.bench.rows() if row.kind == "start"}
    assert {name for name in started if name.startswith("loop-")} == {dev}


def test_the_estimate_counts_the_guard_on_a_paid_model_only(tmp_path: Path) -> None:
    kit = Trying(tmp_path, edit=with_second_paid_model)
    kit.set_setting("month_dollars", 1)
    row = proposal_refused()
    proposer = dataclasses.replace(row.body.proposer, micro_dollars=900_000)
    kit.append(
        dataclasses.replace(row, body=dataclasses.replace(row.body, proposer=proposer))
    )
    tasks = [*dev_of(kit), *held_out_of(kit)]
    # The guard on the second paid model runs every guarded task; the one
    # on the model on this Mac costs nothing.
    trials = (len(tasks) + len([t for t in tasks if is_guarded(t)])) * 3 * 2
    estimate = trials * PER_TRIAL
    assert refused(kit) == (
        "This would take the loop past $1 this month: $0.91 spent, and about"
        f" ${estimate / 1_000_000:,.2f} for the {trials} trials still to run.\n"
    )


def test_a_copy_the_store_refuses_stops_the_try_before_it_spends(
    kit: Trying,
) -> None:
    parts = kit.parts()
    store = parts.configs

    class Refusing:
        """The kit's store, refusing every record it does not hold yet."""

        async def get(self, config_id: str) -> JsonObject | Failure:
            return await store.get(config_id)

        async def put(self, record: JsonObject) -> str | Failure:
            return Failure(
                kind="invalid_input",
                effect="none",
                message="The config is refused: made up.",
                source="made-up",
            )

    runs = len(kit.bench.jobs.jobs)
    refusing = dataclasses.replace(parts, configs=cast(ConfigStore, Refusing()))
    assert asyncio.run(try_candidate(refusing, kit.candidate[:8])) == 1
    assert kit.said().endswith(
        "The guard cannot run on local: The config is refused: made up.\n"
    )
    assert plans(kit) == [EARLIER]
    assert len(kit.bench.jobs.jobs) == runs


def test_the_estimate_counts_only_the_sides_still_to_run(kit: Trying) -> None:
    jobs = kit.bench.jobs
    cut = f"{kit.names()[1]}--candidate"

    def cut_once(job: Job) -> None:
        if job.run_set == cut and jobs.when_run is cut_once:
            jobs.hold_back = 5
            jobs.when_run = lambda job: None

    jobs.when_run = cut_once
    assert kit.tried() == 1
    # Spent so far: the candidate's row, the dev experiment's 102 trials and
    # the held-out baseline's 48. The cut side counts whole: 48 trials more.
    spent = 9_000 + (102 + 48) * PER_TRIAL
    kit.set_setting("month_dollars", 1)
    row = proposal_refused()
    proposer = dataclasses.replace(row.body.proposer, micro_dollars=700_000)
    kit.append(
        dataclasses.replace(row, body=dataclasses.replace(row.body, proposer=proposer))
    )
    assert spent + 700_000 + 48 * PER_TRIAL <= 1_000_000
    assert spent + 700_000 + 96 * PER_TRIAL > 1_000_000
    assert kit.tried() == 0, kit.said()
    assert kit.rows()[-1].kind == "move"


def test_a_try_with_no_priced_held_out_trial_is_refused(tmp_path: Path) -> None:
    kit = Trying(tmp_path, earlier=False)
    assert refused(kit) == (
        "No held-out run set has a priced trial, so the cost of the try cannot"
        " be estimated. Run one held-out experiment with lamplighter bench plan"
        " and bench run first.\n"
    )


def test_a_month_of_held_out_uses_is_refused(kit: Trying) -> None:
    kit.set_setting("held_out_uses_per_month", 1)
    assert refused(kit) == "The held-out set has been used 1 times this month.\n"


def test_a_try_whose_held_out_experiment_started_is_not_counted_again(
    kit: Trying,
) -> None:
    kit.set_setting("held_out_uses_per_month", 2)
    jobs = kit.bench.jobs
    cut = f"{kit.names()[1]}--baseline"

    def cut_once(job: Job) -> None:
        if job.run_set == cut and jobs.when_run is cut_once:
            jobs.hold_back = 5
            jobs.when_run = lambda job: None

    jobs.when_run = cut_once
    assert kit.tried() == 1
    # Its start is the month's second use, so it is carried on.
    assert kit.tried() == 0, kit.said()
    assert kit.rows()[-1].kind == "move"
    # A new held-out experiment would be a third.
    third = kit.bench.candidate.with_name("third.toml")
    third.write_text(
        kit.bench.candidate.read_text().replace("max_steps = 1", "max_steps = 2")
    )
    other = kit.put(third)
    kit.append(withdrawn(kit.candidate, "you"), candidate(other, kit.active))
    assert refused(kit, other) == (
        "The held-out set has been used 2 times this month.\n"
    )


def test_a_held_out_set_used_up_since_its_refresh_is_refused(tmp_path: Path) -> None:
    rule = RULE_FILE.read_text().replace(
        "held_out_uses_per_refresh = 10", "held_out_uses_per_refresh = 1"
    )
    kit = Trying(tmp_path, rule=rule)
    assert refused(kit) == "The held-out set needs at least 5 new tasks first.\n"


def test_a_held_out_set_with_too_little_room_is_refused(kit: Trying) -> None:
    held_out = held_out_of(kit)
    # The latest held-out run set of the config in use fails only three tasks.
    kit.earlier_passes = lambda task: task not in held_out[:3]
    kit.run_aa("made-up-later")
    assert refused(kit) == (
        "Only 3 held-out tasks have room to improve, so the gate cannot keep."
        " Add tasks first.\n"
    )
    kit.earlier_passes = lambda task: task not in held_out[:4]
    kit.run_aa("made-up-last")
    assert kit.tried() == 0, kit.said()


def test_a_changed_checkout_is_refused(kit: Trying) -> None:
    # The service started on the commit; the checkout then changed.
    kit.bench.change()
    assert refused(kit) == f"{NOT_CLEAN}\n"


def test_settings_with_no_loop_table_are_refused(kit: Trying) -> None:
    text = kit.settings.read_text()
    kit.settings.write_text(text[: text.index("[loop]")])
    assert refused(kit) == (
        f"{kit.settings} has no [loop] table, which says what the loop may spend"
        " in a month. Add it as lamplighter.toml in the checkout has it.\n"
    )


@pytest.mark.parametrize(
    ("name", "value"), [("month_dollars", 0), ("held_out_uses_per_month", 0)]
)
def test_a_loop_limit_below_one_is_refused(kit: Trying, name: str, value: int) -> None:
    kit.set_setting(name, value)
    assert refused(kit) == f"{kit.settings}: loop.{name} must be 1 or more.\n"


# The command line.


class NeverRead:
    """A store of secrets that fails the test when the key is read."""

    def get(self, name: str) -> Secret | Failure:
        raise AssertionError(f"the secret {name} was read")

    def put(self, name: str, value: Secret) -> None | Failure:
        raise AssertionError(f"the secret {name} was written")

    def remove(self, name: str) -> None | Failure:
        raise AssertionError(f"the secret {name} was removed")


def test_loop_try_on_the_command_line_refuses_before_reading_the_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    settings = settings_file(tmp_path)
    assert main(["--config", str(settings), "loop", "try", "a" * 8], NeverRead()) == 1
    assert "has no [loop] table" in capsys.readouterr().err


def test_a_try_with_nothing_left_to_run_is_not_stopped_by_the_limit(
    kit: Trying,
) -> None:
    held_out = held_out_of(kit)
    kit.candidate_passes = lambda task: task not in held_out
    assert kit.tried() == 0
    # As if the try were stopped after the held-out run sets and before
    # their decision: the bench ledger without its last row.
    kept = kit.ledger()[:-1]
    assert kept[-1].kind == "run_set"
    kit.bench.ledger = InMemoryLedger()
    for row in kept:
        assert asyncio.run(kit.bench.ledger.append(row)) is None
    kit.set_setting("month_dollars", 1)
    row = proposal_refused()
    proposer = dataclasses.replace(row.body.proposer, micro_dollars=1_000_000)
    kit.append(
        dataclasses.replace(row, body=dataclasses.replace(row.body, proposer=proposer))
    )
    # Every side has run, so the try spends nothing and goes on to decide.
    assert kit.tried() == 0, kit.said()
    assert kit.ledger()[-1].kind == "decision"
    assert "is inconclusive" in kit.out.getvalue()


def test_a_loop_limit_that_is_no_whole_number_is_refused(kit: Trying) -> None:
    text = kit.settings.read_text()
    kit.settings.write_text(text.replace("month_dollars = 40", 'month_dollars = "40"'))
    assert refused(kit).startswith(f"{kit.settings}: the [loop] table cannot be read:")


def test_an_inconclusive_dev_set_goes_on_to_the_held_out_set(kit: Trying) -> None:
    dev = dev_of(kit)
    kit.candidate_passes = lambda task: task not in dev
    assert kit.tried() == 0, kit.said()
    decision = next(
        r
        for r in kit.ledger()
        if isinstance(r, DecisionRow) and r.experiment == kit.names()[0]
    )
    assert from_plain(GateDecision, decision.body.decision).outcome == "inconclusive"
    assert kit.gate_passed().body.candidate == kit.candidate


def test_the_limits_are_checked_again_before_the_held_out_set(kit: Trying) -> None:
    jobs = kit.bench.jobs
    dev_side = f"{kit.names()[0]}--candidate"

    def used_meanwhile(job: Job) -> None:
        # While the dev set runs, the month's held-out uses are lowered to
        # the one already made, as another use elsewhere would leave it.
        if job.run_set == dev_side:
            kit.set_setting("held_out_uses_per_month", 1)

    jobs.when_run = used_meanwhile
    assert kit.tried() == 1
    assert kit.said() == "The held-out set has been used 1 times this month.\n"
    assert plans(kit) == [EARLIER, kit.names()[0]]
    assert kit.rows()[-1].kind == "candidate"


def test_a_try_carried_on_after_a_dev_stop_only_says_it_again(kit: Trying) -> None:
    kit.candidate_passes = is_guarded
    kit.baseline_passes = lambda task: True
    assert kit.tried() == 0
    # The held-out set was never planned, and will not be: no limit applies.
    kit.set_setting("month_dollars", 1)
    kit.set_setting("held_out_uses_per_month", 1)
    row = proposal_refused()
    proposer = dataclasses.replace(row.body.proposer, micro_dollars=1_000_000)
    kit.append(
        dataclasses.replace(row, body=dataclasses.replace(row.body, proposer=proposer))
    )
    assert kit.tried() == 0, kit.said()
    assert "rejected" in kit.out.getvalue()
