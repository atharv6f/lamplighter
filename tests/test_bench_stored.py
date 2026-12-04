"""A stored config as a side of an experiment: its plan, its copies and its job."""

import argparse
import asyncio
from pathlib import Path

import pytest

from lamplighter.app.bench_commands import (
    SideName,
    add_bench_parts,
    bench_command,
    plan_experiment,
)
from lamplighter.app.bench_run import run_experiment
from lamplighter.app.config import load_config
from lamplighter.app.config_record import config_record, record_of
from lamplighter.app.main import config_store, settings_portable_id
from lamplighter.app.stored_configs import configs_folder
from lamplighter.ports import HarnessAgentSpec, PlanRow, canonical_json
from tests.bench_kit import Bench

NAME = "made-up-stored"
WHOLE = [
    ("plan", NAME, ""),
    ("start", NAME, "baseline"),
    ("run_set", NAME, "baseline"),
    ("start", NAME, "candidate"),
    ("run_set", NAME, "candidate"),
    ("decision", NAME, ""),
]


class Stored:
    """A bench whose settings keep their store in the test's folder, and two configs.

    `baseline` and `candidate` are the ids of the records of the bench's
    two settings files, put in that store.
    """

    def __init__(self, tmp_path: Path) -> None:
        self.bench = Bench(tmp_path)
        self.store = tmp_path / "store"
        for settings in (self.bench.baseline, self.bench.candidate):
            text = settings.read_text()
            settings.write_text(
                text.replace('dir = "~/.lamplighter"', f'dir = "{self.store}"', 1)
            )
        self.baseline = self.put(self.bench.baseline)
        self.candidate = self.put(self.bench.candidate)

    def put(self, settings: Path) -> str:
        found = asyncio.run(
            config_store(str(self.store)).put(config_record(load_config(settings)))
        )
        assert isinstance(found, str), found
        return found

    def file(self, config_id: str) -> Path:
        return configs_folder(str(self.store)) / f"{config_id}.json"

    def plan(self, baseline: SideName, candidate: SideName) -> int:
        bench = self.bench
        return asyncio.run(
            plan_experiment(
                bench.parts(),
                NAME,
                bench.baseline,
                (baseline, candidate),
                "held_out",
                "",
            )
        )

    def run(self) -> int:
        bench = self.bench
        return asyncio.run(run_experiment(bench.parts(), NAME, bench.baseline))

    def plan_row(self) -> PlanRow:
        row = self.bench.rows()[0]
        assert isinstance(row, PlanRow)
        return row


@pytest.fixture
def stored(tmp_path: Path) -> Stored:
    return Stored(tmp_path)


# The plan.


def test_a_plan_of_two_stored_configs_names_their_files_and_ids(
    stored: Stored,
) -> None:
    assert stored.plan(stored.baseline, stored.candidate[:8]) == 0
    row = stored.plan_row()
    assert row.config_ids == (stored.baseline, stored.candidate)
    for named, config_id in (
        (row.body.baseline, stored.baseline),
        (row.body.candidate, stored.candidate),
    ):
        assert named.path == str(stored.file(config_id).resolve())
        # The store writes a config's canonical text, so its file hashes to its id.
        assert named.sha256 == config_id
    assert f"Planned {NAME}:" in stored.bench.out.getvalue()


def test_a_settings_file_and_its_stored_config_are_one_config(stored: Stored) -> None:
    assert stored.plan(stored.bench.baseline, stored.baseline) == 0
    row = stored.plan_row()
    assert row.config_ids == (stored.baseline, stored.baseline)
    assert row.body.baseline.path == str(stored.bench.baseline.resolve())
    assert row.body.candidate.path == str(stored.file(stored.baseline).resolve())
    assert "it is an A/A experiment" in stored.bench.out.getvalue()


def test_a_name_that_is_no_stored_config_is_refused(stored: Stored) -> None:
    assert stored.plan(stored.baseline, "0" * 64) == 1
    assert "names no stored config" in stored.bench.said()
    assert stored.plan(stored.baseline, stored.candidate[:7]) == 1
    assert stored.bench.rows() == []


def test_a_stored_file_that_does_not_hold_its_config_is_refused(
    stored: Stored,
) -> None:
    other = stored.file(stored.candidate).read_bytes()
    stored.file(stored.baseline).write_bytes(other)
    assert stored.plan(stored.baseline, stored.candidate) == 1
    assert stored.bench.said() == (
        f"The stored config {stored.file(stored.baseline)} does not hold the"
        " config of its name.\n"
    )
    assert stored.bench.rows() == []


def test_a_stored_config_whose_server_this_place_does_not_name_is_refused(
    stored: Stored,
) -> None:
    # The repo's settings name the server of their own local model, so the
    # stored config runs a local model of another name.
    local = stored.bench.candidate.with_name("local.toml")
    text = stored.bench.candidate.read_text()
    local.write_text(text.replace('"local"', '"other-local"'))
    config_id = stored.put(local)
    assert stored.plan(stored.baseline, config_id) == 1
    said = stored.bench.said()
    assert said.startswith(f"{stored.file(config_id)}: ")
    assert "local" in said
    assert stored.bench.rows() == []


def test_a_stored_file_that_is_no_config_is_refused(stored: Stored) -> None:
    stored.file(stored.baseline).write_text("[]")
    assert stored.plan(stored.baseline, stored.candidate) == 1
    assert stored.bench.said() == (
        f"{stored.file(stored.baseline)}: a stored config is a JSON object\n"
    )
    assert stored.bench.rows() == []


def test_a_settings_file_named_as_a_stored_one_is_refused(stored: Stored) -> None:
    named = stored.bench.candidate.with_name("candidate.json")
    stored.bench.candidate.rename(named)
    assert stored.plan(stored.baseline, named) == 1
    assert "would be read back as a stored config" in stored.bench.said()
    assert stored.bench.rows() == []


def test_settings_that_say_no_place_stop_a_plan_of_a_stored_config(
    stored: Stored,
) -> None:
    stored.bench.baseline.write_text("[store]\n")
    assert stored.plan(stored.baseline, stored.candidate) == 1
    assert stored.bench.said().startswith(f"{stored.bench.baseline}: ")


# The run.


def test_each_stored_side_runs_its_copy_beside_the_place_settings(
    stored: Stored,
) -> None:
    stored.plan(stored.baseline, stored.candidate)
    assert stored.run() == 0
    bench = stored.bench
    assert bench.kinds() == WHOLE
    for job, config_id in zip(
        bench.jobs.jobs, (stored.baseline, stored.candidate), strict=True
    ):
        agent = job.agent
        assert isinstance(agent, HarnessAgentSpec)
        folder = bench.folder / "run_sets" / job.run_set
        assert agent.config == str(folder / "config.json")
        assert agent.settings == str(folder / "settings.toml")
        assert (folder / "config.json").read_bytes() == stored.file(
            config_id
        ).read_bytes()
        # Both sides run where the settings file of `bench run` says.
        assert (folder / "settings.toml").read_bytes() == bench.baseline.read_bytes()
        assert agent.portable_config_id == config_id


def test_a_settings_side_beside_a_stored_one_gives_no_config(stored: Stored) -> None:
    stored.plan(stored.bench.baseline, stored.candidate)
    assert stored.run() == 0
    baseline, candidate = (job.agent for job in stored.bench.jobs.jobs)
    assert isinstance(baseline, HarnessAgentSpec)
    assert isinstance(candidate, HarnessAgentSpec)
    assert baseline.config is None
    assert candidate.config is not None
    assert baseline.portable_config_id == settings_portable_id(
        load_config(stored.bench.baseline)
    )


def test_a_stored_file_changed_since_the_plan_is_refused_before_the_start(
    stored: Stored,
) -> None:
    stored.plan(stored.baseline, stored.candidate)
    record = stored.file(stored.baseline)
    planned = record.read_bytes()
    # The same record in other bytes: still that config, but not that file.
    record.write_text(canonical_json(record_of(planned)) + "\n")
    assert stored.run() == 1
    assert "is not the one the plan names. Plan a new experiment." in (
        stored.bench.said()
    )
    assert [kind for kind, _, _ in stored.bench.kinds()] == ["plan"]
    assert stored.bench.jobs.jobs == []
    # The refused copy is not kept: with the planned file back, it runs.
    record.write_bytes(planned)
    assert stored.run() == 0
    assert stored.bench.kinds() == WHOLE


def test_a_side_refused_for_its_place_runs_once_the_place_is_fixed(
    stored: Stored,
) -> None:
    stored.plan(stored.baseline, stored.candidate)
    good = stored.bench.baseline.read_text()
    stored.bench.baseline.write_text("[store]\n")
    assert stored.run() == 1
    assert [kind for kind, _, _ in stored.bench.kinds()] == ["plan"]
    stored.bench.baseline.write_text(good)
    assert stored.run() == 0
    assert stored.bench.kinds() == WHOLE


def test_a_carried_on_side_keeps_the_place_it_started_with(stored: Stored) -> None:
    stored.plan(stored.baseline, stored.candidate)
    bench = stored.bench
    bench.jobs.hold_back = 2
    assert stored.run() == 1
    place = bench.folder / "run_sets" / f"{NAME}--baseline" / "settings.toml"
    first = place.read_bytes()
    bench.baseline.write_text(bench.baseline.read_text() + "\n# A made-up change.\n")
    assert stored.run() == 0
    assert place.read_bytes() == first
    assert bench.kinds() == WHOLE


# The command line.


def _command(stored: Stored, *words: str) -> int:
    parser = argparse.ArgumentParser()
    add_bench_parts(parser)
    args = parser.parse_args(words)
    bench = stored.bench
    return asyncio.run(bench_command(bench.parts(), args, bench.baseline))


def test_the_command_line_names_either_side_by_a_stored_id(stored: Stored) -> None:
    assert (
        _command(
            stored,
            "plan",
            NAME,
            "--baseline-config",
            stored.baseline[:8],
            "--candidate-config",
            stored.candidate,
            "--split",
            "dev",
        )
        == 0
    )
    assert stored.plan_row().config_ids == (stored.baseline, stored.candidate)
    assert _command(stored, "run", "--experiment", NAME) == 0
    assert stored.bench.kinds() == WHOLE
    agents = [job.agent for job in stored.bench.jobs.jobs]
    assert all(isinstance(a, HarnessAgentSpec) and a.config for a in agents)


def test_with_no_stored_baseline_the_settings_file_is_the_baseline(
    stored: Stored,
) -> None:
    assert _command(stored, "plan", NAME, "--candidate-config", stored.candidate) == 0
    row = stored.plan_row()
    assert row.body.baseline.path == str(stored.bench.baseline.resolve())
    assert row.config_ids[1] == stored.candidate


def test_a_candidate_is_named_once(stored: Stored) -> None:
    candidate = str(stored.bench.candidate)
    with pytest.raises(SystemExit):
        _command(stored, "plan", NAME)
    with pytest.raises(SystemExit):
        _command(
            stored,
            "plan",
            NAME,
            "--candidate",
            candidate,
            "--candidate-config",
            stored.candidate,
        )


def test_an_empty_id_is_refused_on_either_side(stored: Stored) -> None:
    empty_baseline = ("--baseline-config", "", "--candidate-config", stored.candidate)
    assert _command(stored, "plan", NAME, *empty_baseline) == 1
    assert _command(stored, "plan", NAME, "--candidate-config", "") == 1
    assert stored.bench.said().count("'' names no stored config.") == 2
    assert stored.bench.rows() == []
