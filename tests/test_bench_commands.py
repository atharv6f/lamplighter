"""`bench tasks`, `check`, `plan`, `ledger` and `show` on the two fakes."""

import argparse
import asyncio
import dataclasses
import json
import tomllib
from pathlib import Path

import pytest

from lamplighter.app.bench_commands import (
    GateSplit,
    add_bench_parts,
    bench_command,
    check_tasks,
    correct_row,
    list_tasks,
    plan_experiment,
    plan_guard_experiment,
    show_ledger,
    show_trial,
)
from lamplighter.app.bench_lines import ledger_line, run_set_line
from lamplighter.app.bench_parts import AS_ROOT, NO_CHECKOUT, NOT_CLEAN
from lamplighter.app.bench_run import run_experiment, run_loose
from lamplighter.app.bench_show import MOST_RESULT_CHARS
from lamplighter.app.main import main
from lamplighter.app.task_files import GATE, TASK_SETS, task_files
from lamplighter.bench import (
    HARNESS,
    ConfigLadder,
    GateRule,
    rule_hash,
    task_set_hash,
)
from lamplighter.ports import (
    CheckEnd,
    CorrectionRow,
    Job,
    JsonValue,
    PlanRow,
    ReferenceAgentSpec,
    RunnerAgentSpec,
    RunSetRow,
    row_text,
)
from tests.bench.test_run_set import PLAN, built_run_set, whole_trials
from tests.bench_kit import (
    HARBOR_VERSION,
    HARD_TASKS,
    RULE,
    TASKS,
    USER,
    Bench,
    git,
)
from tests.ledger_kit import audited, bakeoff_candidate, bakeoff_rule, planted
from tests.test_bench_trial import quick_settings

NAME = "made-up"


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(tmp_path)


def _plan(
    bench: Bench,
    name: str = NAME,
    split: GateSplit = "held_out",
    baseline: Path | None = None,
    candidate: Path | None = None,
) -> int:
    return asyncio.run(
        plan_experiment(
            bench.parts(),
            name,
            bench.baseline,
            (baseline or bench.baseline, candidate or bench.candidate),
            split,
            "A made-up note.",
        )
    )


def _commit(bench: Bench, path: str, text: str) -> None:
    (bench.root / path).write_text(text)
    git(bench.root, "add", "-A")
    git(bench.root, "commit", "-qm", "Made-up change")


# `bench tasks`.


def test_tasks_lists_each_task_with_its_group_and_side_and_the_hash(
    bench: Bench,
) -> None:
    assert list_tasks(bench.parts(), GATE) == 0
    lines = bench.out.getvalue().splitlines()
    side = "dev" if "code-one" in _dev(bench) else "held_out"
    assert lines[0] == f"code-one  code  {side}"
    assert len(lines) == 13
    files = task_files(bench.root, GATE)
    assert isinstance(files, list)
    assert lines[-1] == f"task set hash: {task_set_hash(files)}"
    assert bench.said() == ""


def _dev(bench: Bench) -> list[str]:
    split = tomllib.loads((bench.root / "bench" / "split.toml").read_text())
    return split["dev"]


def test_a_split_that_is_not_the_functions_is_a_fault(bench: Bench) -> None:
    path = bench.root / "bench" / "split.toml"
    split = tomllib.loads(path.read_text())
    dev, held_out = split["dev"], split["held_out"]
    dev[0], held_out[0] = held_out[0], dev[0]
    path.write_text(
        f'seed = "{split["seed"]}"\ndev = {json.dumps(dev)}\n'
        f"held_out = {json.dumps(held_out)}\n"
        "added = []\nretired = []\n"
    )
    assert list_tasks(bench.parts(), GATE) == 1
    assert "bench/split.toml is not what the split function gives" in bench.said()


def test_a_task_that_breaks_a_rule_is_a_fault_named_by_its_task(bench: Bench) -> None:
    (bench.root / "bench" / "tasks" / "code-one" / "instruction.md").write_text(
        "Change /app/settings.ini.\n"
    )
    assert list_tasks(bench.parts(), GATE) == 1
    assert bench.said().startswith("code-one: instruction.md names /app")


def test_a_task_file_that_git_ignores_is_a_fault(bench: Bench) -> None:
    (bench.root / ".gitignore").write_text("*.db\n")
    (bench.root / "bench" / "tasks" / "code-one" / "tests" / "data.db").write_text("")
    assert list_tasks(bench.parts(), GATE) == 1
    assert (
        "bench/tasks/code-one/tests/data.db is left out by .gitignore" in bench.said()
    )


# `bench plan`.


def test_a_plan_is_one_row_with_the_rule_tasks_settings_and_code(
    bench: Bench,
) -> None:
    assert _plan(bench) == 0
    (row,) = bench.rows()
    assert isinstance(row, PlanRow)
    body = row.body
    assert (row.experiment, row.code_revision) == (NAME, bench.revision())
    assert body.split == "held_out" and len(body.tasks) == 2
    assert not set(body.tasks) & set(_dev(bench))
    assert (body.trials_per_task, body.harbor_version, body.note) == (
        3,
        HARBOR_VERSION,
        "A made-up note.",
    )
    assert body.rule["alpha_permille"] == 50 and len(body.rule_hash) == 64
    assert body.baseline.path == str(bench.baseline.resolve())
    assert len(set(row.config_ids)) == 2
    files = task_files(bench.root, GATE)
    assert isinstance(files, list) and body.task_set_hash == task_set_hash(files)


def test_a_plan_on_the_dev_set_takes_the_dev_tasks(bench: Bench) -> None:
    assert _plan(bench, split="dev") == 0
    plan = bench.rows()[0]
    assert isinstance(plan, PlanRow)
    assert list(plan.body.tasks) == sorted(_dev(bench))


def held_out_groups(bench: Bench) -> set[str]:
    split = tomllib.loads((bench.root / "bench" / "split.toml").read_text())
    return {task.rsplit("-", 1)[0] for task in split["held_out"]}


def test_a_guard_plan_takes_the_guard_groups_tasks_of_both_sets(
    bench: Bench,
) -> None:
    groups = held_out_groups(bench) | {"honesty"}
    planned = plan_guard_experiment(
        bench.parts(),
        NAME,
        bench.baseline,
        (bench.baseline, bench.candidate),
        groups,
        "A made-up note.",
    )
    assert asyncio.run(planned) == 0
    (row,) = bench.rows()
    assert isinstance(row, PlanRow)
    assert row.body.split == "guard"
    assert sorted(row.body.tasks) == sorted(
        task for task in TASKS if task.rsplit("-", 1)[0] in groups
    )
    assert set(row.body.tasks) & set(_dev(bench))
    assert f"{len(row.body.tasks)} tasks on the guard set" in bench.out.getvalue()


def test_a_plan_of_the_same_settings_twice_is_an_a_a_experiment(bench: Bench) -> None:
    assert _plan(bench, candidate=bench.baseline) == 0
    ids = bench.rows()[0].config_ids
    assert ids[0] == ids[1]
    assert "A/A experiment" in bench.out.getvalue()


def test_a_second_plan_of_one_name_is_refused(bench: Bench) -> None:
    assert _plan(bench) == 0
    assert _plan(bench) == 1
    assert bench.said() == f"The name {NAME} is taken.\n"
    assert len(bench.rows()) == 1


def test_a_plan_named_as_a_loose_run_set_is_refused(bench: Bench) -> None:
    parts = bench.parts()
    loose = run_loose(parts, NAME, HARNESS, (), bench.baseline, "", GATE)
    assert asyncio.run(loose) == 0
    assert _plan(bench) == 1
    assert bench.said() == f"The name {NAME} is taken.\n"


def test_a_plan_on_no_checkout_or_a_changed_one_is_refused(bench: Bench) -> None:
    bench.change()
    assert _plan(bench) == 1
    bench.root = bench.root / "src"
    assert _plan(bench) == 1
    assert bench.said() == f"{NOT_CLEAN}\n{NO_CHECKOUT}\n"
    assert bench.rows() == []


def test_settings_that_do_not_load_are_refused_with_their_path(
    bench: Bench, tmp_path: Path
) -> None:
    missing = tmp_path / "missing.toml"
    assert _plan(bench, baseline=missing) == 1
    assert bench.said().startswith(f"{missing}: ")
    broken = tmp_path / "broken.toml"
    broken.write_text(quick_settings(max_steps="0"))
    assert _plan(bench, candidate=broken) == 1
    assert f"{broken}: run.max_steps must be at least 1" in bench.said()
    assert bench.rows() == []


def test_a_rule_that_does_not_pass_is_refused_with_its_line(bench: Bench) -> None:
    _commit(bench, "bench/gate_rule.toml", RULE.replace("= 50\n", "= 500\n", 1))
    assert _plan(bench) == 1
    assert bench.said() == "The gate rule's alpha_permille must be 1 to 499.\n"


def test_a_broken_task_set_is_refused_with_its_first_fault(bench: Bench) -> None:
    path = "bench/tasks/code-one/environment/.dockerignore"
    _commit(bench, path, "*\n")
    assert _plan(bench) == 1
    assert bench.said() == (
        "code-one: environment/.dockerignore is not the one line .DS_Store.\n"
    )


# `bench ledger`.


def test_the_ledger_prints_one_line_per_row(bench: Bench) -> None:
    _plan(bench)
    asyncio.run(run_experiment(bench.parts(), NAME, bench.baseline))
    bench.out.truncate(0)
    bench.out.seek(0)
    assert asyncio.run(show_ledger(bench.parts(), None)) == 0
    lines = bench.out.getvalue().splitlines()
    assert [line.split("  ")[2] for line in lines] == [
        "plan",
        "start",
        "run_set",
        "start",
        "run_set",
        "decision",
    ]
    assert lines[2].endswith(
        "6 passed, 0 failed, 0 infra, of 6 trials;"
        " ladders private local, default frontier; 0 escalated"
    )


def test_a_run_set_row_kept_before_its_ladders_prints_without_them(
    bench: Bench,
) -> None:
    _plan(bench)
    asyncio.run(run_experiment(bench.parts(), NAME, bench.baseline))
    row = next(r for r in bench.rows() if isinstance(r, RunSetRow))
    old = dict(row.body.run_set)
    del old["models"], old["ladders"]
    kept = dataclasses.replace(row, body=dataclasses.replace(row.body, run_set=old))
    assert ledger_line(kept).endswith("6 passed, 0 failed, 0 infra, of 6 trials")


def test_the_run_set_line_names_each_ladder_and_counts_the_escalations() -> None:
    found = built_run_set(PLAN, whole_trials())
    moved = dataclasses.replace(found.trials[0], escalated=True)
    found = dataclasses.replace(
        found,
        trials=(moved, *found.trials[1:]),
        ladders=(*found.ladders, ConfigLadder("private", ("local",))),
    )
    assert run_set_line(found) == (
        "made-up-run: 6 passed, 0 failed, 0 infra, of 6 trials;"
        " ladders default local then frontier, private local; 1 escalated"
    )


def test_a_bake_off_row_is_printed_with_its_stage_and_candidate(bench: Bench) -> None:
    for row in (bakeoff_rule(), bakeoff_candidate()):
        assert asyncio.run(bench.ledger.append(row)) is None
    assert asyncio.run(show_ledger(bench.parts(), None)) == 0
    lines = bench.out.getvalue().splitlines()
    assert [line.split("  ", 4)[4] for line in lines] == [
        "bake-off rule",
        "bake-off candidate llama.cpp made-up-27b",
    ]


def test_a_planted_row_is_printed_with_its_check_and_its_counts(bench: Bench) -> None:
    row = planted(("fail", "fail", "unknown", "fail", "pass", "pass", "fail"))
    assert asyncio.run(bench.ledger.append(row)) is None
    assert asyncio.run(show_ledger(bench.parts(), None)) == 0
    [line] = bench.out.getvalue().splitlines()
    assert line.split("  ", 4)[4] == (
        "made-up-check caught 3 of 5 wrong cases, passed 1 of 2 right"
    )


def test_a_label_is_printed_with_its_check_run_and_answer(bench: Bench) -> None:
    assert asyncio.run(bench.ledger.append(audited(answer="wrong"))) is None
    assert asyncio.run(show_ledger(bench.parts(), None)) == 0
    [line] = bench.out.getvalue().splitlines()
    assert line.split("  ", 4)[4] == (
        "made-up-check passed made-up-session/made-up-run, labelled wrong"
    )


def test_one_experiments_rows_are_printed_in_full_with_the_noise_floor(
    bench: Bench,
) -> None:
    _plan(bench, candidate=bench.baseline)
    asyncio.run(run_experiment(bench.parts(), NAME, bench.baseline))
    bench.out.truncate(0)
    bench.out.seek(0)
    assert asyncio.run(show_ledger(bench.parts(), NAME)) == 0
    lines = bench.out.getvalue().splitlines()
    assert lines[:6] == [row_text(row) for row in bench.rows()]
    assert lines[6].startswith("Noise floor, from the A/A experiment made-up:")
    assert asyncio.run(show_ledger(bench.parts(), "no-such")) == 1


def test_a_correction_is_a_row_about_another(bench: Bench) -> None:
    _plan(bench)
    planned = bench.rows()[0]
    assert asyncio.run(correct_row(bench.parts(), planned.row_id, "Made up.")) == 0
    correction = bench.rows()[1]
    assert isinstance(correction, CorrectionRow)
    assert (correction.experiment, correction.body.corrects) == (NAME, planned.row_id)
    assert asyncio.run(correct_row(bench.parts(), "no-such-row", "Made up.")) == 1
    assert bench.said() == "The ledger has no row no-such-row.\n"
    assert len(bench.rows()) == 2


def test_tasks_lists_a_tier_all_on_the_dev_side_with_no_split_file(
    bench: Bench,
) -> None:
    assert list_tasks(bench.parts(), TASK_SETS["hard"]) == 0
    lines = bench.out.getvalue().splitlines()
    assert lines[:2] == [f"{name}  files  dev" for name in HARD_TASKS]
    files = task_files(bench.root, TASK_SETS["hard"])
    assert isinstance(files, list)
    assert {f.path.split("/")[3] for f in files} == set(HARD_TASKS)
    assert lines[-1] == f"task set hash: {task_set_hash(files)}"
    assert bench.errors.getvalue() == ""


def test_an_empty_tier_is_a_fault(bench: Bench) -> None:
    assert list_tasks(bench.parts(), TASK_SETS["easy"]) == 1
    assert bench.errors.getvalue() == "There is no task.\n"


# `bench check`.


def test_check_of_a_tier_runs_its_tasks_from_its_folder(bench: Bench) -> None:
    assert asyncio.run(check_tasks(bench.parts(), TASK_SETS["hard"])) == 0
    reference, nop = bench.check_jobs.jobs
    for job in (reference, nop):
        assert (job.tasks, job.task_folder) == (HARD_TASKS, "bench/tiers/hard")
    assert bench.out.getvalue() == "2 of 2 tasks kept the rule.\n"


def test_check_runs_the_reference_three_times_and_nothing_once_on_every_task(
    bench: Bench,
) -> None:
    assert asyncio.run(check_tasks(bench.parts(), GATE)) == 0
    reference, nop = bench.check_jobs.jobs
    # The reference solution runs as this process's user, as commands do.
    assert reference.agent == ReferenceAgentSpec("reference", USER)
    assert nop.agent == RunnerAgentSpec("runner", "nop", None, {})
    assert (reference.attempts, nop.attempts) == (3, 1)
    assert len(reference.tasks) == 12 and not reference.network and not nop.network
    assert reference.run_set.endswith("-reference") and nop.run_set.endswith("-nop")
    assert bench.rows() == [] and bench.jobs.jobs == []
    assert bench.out.getvalue() == "12 of 12 tasks kept the rule.\n"


def test_check_names_each_task_whose_oracle_fails_or_whose_nothing_passes(
    bench: Bench,
) -> None:
    def checked(job: Job, task: str, attempt: int) -> CheckEnd:
        oracle = isinstance(job.agent, ReferenceAgentSpec)
        if task == "code-one" and oracle and attempt == 1:
            return "failed"
        if task == "data-two" and not oracle:
            return "passed"
        return "passed" if oracle else "failed"

    bench.checked = checked
    assert asyncio.run(check_tasks(bench.parts(), GATE)) == 1
    assert bench.said().splitlines() == [
        "code-one: the reference solution passed 2 of 3 trials.",
        "data-two: doing nothing should fail once, and the check ended: passed.",
    ]
    assert bench.out.getvalue() == "10 of 12 tasks kept the rule.\n"


RULE_LINE = "Rule: The made-up file holds the made-up answer."


def _printing(bench: Bench, said: str) -> None:
    # Doing nothing fails every task, and on code-one its check prints `said`.
    def checked(job: Job, task: str, attempt: int) -> CheckEnd:
        if isinstance(job.agent, ReferenceAgentSpec):
            return "passed"
        if task == "code-one":
            folder = bench.trial_folders / job.run_set / f"{task}__{attempt}"
            (folder / "verifier").mkdir(parents=True)
            (folder / "verifier" / "test-stdout.txt").write_text(said)
        return "failed"

    bench.checked = checked
    rules = bench.root / "bench" / "tasks" / "code-one" / "tests" / "rules.txt"
    # A blank line and a note are no rule lines.
    rules.write_text(f"{RULE_LINE}\n\nA note for whoever edits the task.\n")


def test_check_passes_a_task_whose_check_prints_a_listed_rule_line(
    bench: Bench,
) -> None:
    _printing(bench, f"  {RULE_LINE}  \nmade-up.txt holds 41.\n")
    assert asyncio.run(check_tasks(bench.parts(), GATE)) == 0
    assert bench.out.getvalue() == "12 of 12 tasks kept the rule.\n"


@pytest.mark.parametrize(
    ("said", "faults"),
    [
        (
            f"{RULE_LINE} It holds 41.\n",
            [
                f"code-one: doing nothing printed {RULE_LINE + ' It holds 41.'!r},"
                " which tests/rules.txt does not list.",
                "code-one: doing nothing printed no line tests/rules.txt lists.",
            ],
        ),
        (
            f"{RULE_LINE}\nRule: Made up on the spot.\n",
            [
                "code-one: doing nothing printed 'Rule: Made up on the spot.',"
                " which tests/rules.txt does not list."
            ],
        ),
        (
            "made-up.txt holds 41.\n\nA note for whoever edits the task.\n",
            ["code-one: doing nothing printed no line tests/rules.txt lists."],
        ),
    ],
)
def test_check_names_a_task_whose_check_prints_no_listed_rule_line_or_another(
    bench: Bench, said: str, faults: list[str]
) -> None:
    _printing(bench, said)
    assert asyncio.run(check_tasks(bench.parts(), GATE)) == 1
    assert bench.said().splitlines() == faults
    assert bench.out.getvalue() == "11 of 12 tasks kept the rule.\n"


def test_check_names_a_task_with_rules_whose_check_printed_nothing(
    bench: Bench,
) -> None:
    _printing(bench, "")
    # As when the check left no output.
    bench.checked = lambda job, task, n: (
        "passed" if isinstance(job.agent, ReferenceAgentSpec) else "failed"
    )
    assert asyncio.run(check_tasks(bench.parts(), GATE)) == 1
    assert bench.said() == (
        "code-one: doing nothing printed no line tests/rules.txt lists.\n"
    )


def test_a_check_that_passed_doing_nothing_is_not_asked_for_a_rule_line(
    bench: Bench,
) -> None:
    _printing(bench, "")
    bench.checked = lambda job, task, n: "passed"
    assert asyncio.run(check_tasks(bench.parts(), GATE)) == 1
    assert "rules.txt" not in bench.said()


def test_check_as_root_is_refused_and_runs_nothing(bench: Bench) -> None:
    bench.user = (0, 0)
    assert asyncio.run(check_tasks(bench.parts(), GATE)) == 1
    assert bench.said() == AS_ROOT + "\n"
    assert bench.check_jobs.jobs == []


def test_two_checks_never_share_a_job_folder(bench: Bench) -> None:
    asyncio.run(check_tasks(bench.parts(), GATE))
    asyncio.run(check_tasks(bench.parts(), GATE))
    names = [job.run_set for job in bench.check_jobs.jobs]
    assert len(set(names)) == 4


# `bench show`.


def _exported(folder: Path, events: list[JsonValue]) -> None:
    export = folder / "harness" / "export"
    export.mkdir(parents=True)
    lines = [json.dumps(event) for event in events]
    (export / "events.jsonl").write_text("\n".join(lines) + "\n")


def test_show_prints_a_trials_transcript_and_outcome(bench: Bench) -> None:
    long = "x" * (MOST_RESULT_CHARS + 10)
    reply: JsonValue = {
        "role": "assistant",
        "parts": [
            {"kind": "text", "text": "Looking."},
            {"kind": "tool_call", "id": "c1", "name": "shell", "arguments": {"a": 1}},
        ],
    }
    result: JsonValue = {"call_id": "c1", "text": long, "is_error": False}
    events: list[JsonValue] = [
        {"type": "run_started", "payload": {}},
        {"type": "user_message", "payload": {"text": "Fix the made-up file."}},
        {"type": "model_response", "payload": {"message": reply}},
        {"type": "tool_result", "payload": result},
        {"type": "run_end", "payload": {"reason": "done", "detail": ""}},
    ]
    _plan(bench, split="dev")
    asyncio.run(run_experiment(bench.parts(), NAME, bench.baseline))
    run_set = f"{NAME}--baseline"
    task = _dev(bench)[0]
    # The second attempt is the second to start.
    _exported(bench.trial_folders / run_set / f"{task}__1", events)
    bench.out.truncate(0)
    bench.out.seek(0)
    assert asyncio.run(show_trial(bench.parts(), run_set, task, 2)) == 0
    assert bench.out.getvalue().splitlines() == [
        "Instruction: Fix the made-up file.",
        "Reply: Looking.",
        'Tool call c1: shell {"a":1}',
        f"Result of c1: {'x' * MOST_RESULT_CHARS}",
        f"(cut: {MOST_RESULT_CHARS + 10} characters in all)",
        "The run ended: done.",
        "Outcome: pass.",
    ]


def test_show_of_a_trial_with_no_export_says_where_the_agents_log_is(
    bench: Bench,
) -> None:
    bench.record = lambda job, task, n: None
    parts = bench.parts()
    asyncio.run(
        run_loose(parts, "made-up-loose", "terminus-2", (), bench.baseline, "", GATE)
    )
    trials = asyncio.run(bench.jobs.trials("made-up-loose"))
    assert isinstance(trials, tuple)
    task = trials[0].task
    bench.out.truncate(0)
    bench.out.seek(0)
    assert asyncio.run(show_trial(bench.parts(), "made-up-loose", task, 1)) == 0
    folder = trials[0].folder
    assert bench.out.getvalue().splitlines() == [
        f"{folder} has no export of this harness. Harbor keeps an agent's own log"
        f" in {folder}/agent.",
        "No trial record. The check ended: passed.",
    ]


def test_show_of_a_trial_that_is_not_there_is_refused(bench: Bench) -> None:
    assert asyncio.run(show_trial(bench.parts(), "no-such", "code-one", 1)) == 1
    assert bench.said() == "no-such has no trial 1 of code-one.\n"


# Every part.


def test_no_bench_command_opens_the_services_store(
    bench: Bench, tmp_path: Path
) -> None:
    store = tmp_path / "service-store"
    for settings in (bench.baseline, bench.candidate):
        settings.write_text(
            settings.read_text().replace('dir = "~/.lamplighter"', f'dir = "{store}"')
        )
    assert f'dir = "{store}"' in bench.baseline.read_text()
    parts = bench.parts()
    assert list_tasks(parts, GATE) == 0
    assert asyncio.run(check_tasks(parts, GATE)) == 0
    assert _plan(bench) == 0
    assert asyncio.run(run_experiment(parts, NAME, bench.baseline)) == 0
    assert (
        asyncio.run(
            run_loose(parts, "made-up-loose", HARNESS, (), bench.baseline, "", GATE)
        )
        == 0
    )
    assert asyncio.run(show_ledger(parts, NAME)) == 0
    task = _dev(bench)[0]
    assert asyncio.run(show_trial(parts, "made-up-loose", task, 1)) == 0
    assert not store.exists()


def test_bench_with_no_part_is_a_usage_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(["bench"])
    assert stopped.value.code == 2
    assert "required: action" in capsys.readouterr().err


def test_the_rule_hash_in_a_plan_is_the_checked_in_rules(bench: Bench) -> None:
    _plan(bench)
    plan = bench.rows()[0]
    rule = bench.parts().rule()
    assert isinstance(rule, GateRule) and isinstance(plan, PlanRow)
    assert plan.body.rule_hash == rule_hash(rule)


def test_the_bench_command_loads_no_settings_file_of_the_harness(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    missing = tmp_path / "missing.toml"
    assert main(["--config", str(missing), "bench", "ledger"]) == 0
    assert capsys.readouterr() == ("", "")
    assert (tmp_path / "lamplighter-bench").is_dir()


def _parsed(*words: str) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    add_bench_parts(parser)
    return parser.parse_args(words)


def test_set_names_the_gate_unless_given_and_only_known_sets(
    capsys: pytest.CaptureFixture[str],
) -> None:
    for action in ("tasks", "check"):
        assert _parsed(action).task_set == "gate"
    assert _parsed("run", "made-up", "--set", "very-hard").task_set == "very-hard"
    with pytest.raises(SystemExit):
        _parsed("run", "made-up", "--set", "made-up-tier")
    assert "invalid choice" in capsys.readouterr().err


def test_an_experiment_runs_on_the_gates_tasks_only(bench: Bench) -> None:
    args = _parsed("run", "--experiment", "made-up", "--set", "hard")
    assert asyncio.run(bench_command(bench.parts(), args, bench.baseline)) == 1
    assert "--set" in bench.errors.getvalue()
    assert bench.jobs.jobs == [] and bench.rows() == []


def test_run_passes_its_set_to_the_loose_run_set(bench: Bench) -> None:
    args = _parsed("run", "made-up-hard", "--set", "hard")
    assert asyncio.run(bench_command(bench.parts(), args, bench.baseline)) == 0
    (job,) = bench.jobs.jobs
    assert job.task_folder == "bench/tiers/hard"
