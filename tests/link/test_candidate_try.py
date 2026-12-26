"""A candidate's trial on the link: what it checks first, and the try as long work."""

import asyncio
from pathlib import Path

import pytest

from lamplighter.app.link import LongWork, SignalHub
from lamplighter.app.link.act_runner import Plan, Started
from lamplighter.app.link.candidate_try import candidate_try
from lamplighter.app.link.candidates import candidate_get
from lamplighter.app.link.long_work import Progress
from lamplighter.app.loop_try import STOPPED
from lamplighter.ports import Failure, Job, MoveRow, OperationEnd, OperationRow
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    CandidateGetParams,
    CandidateGetReturns,
    CandidateTryParams,
)
from tests.fake_clock import FakeClock
from tests.link.act_kit import Linked, asked, linked, refused, run
from tests.rollout_kit import THIRD, candidate, gate_passed, override, withdrawn
from tests.test_loop_promote import unmeasured_candidate
from tests.test_loop_try import EARLIER, Trying


class _Steps:
    """An operation store that keeps each line the work says, and nothing else."""

    def __init__(self) -> None:
        self.lines: list[str] = []

    async def progress(
        self, operation_id: str, done: int | None, of: int | None, line: str | None
    ) -> None | Failure:
        del operation_id, done, of
        assert line is not None
        self.lines.append(line)
        return None

    async def get(self, operation_id: str) -> OperationRow | None | Failure:
        raise AssertionError("the work read a row")

    async def all(self) -> tuple[OperationRow, ...] | Failure:
        raise AssertionError("the work read the rows")

    async def end(self, operation_id: str, ending: OperationEnd) -> None | Failure:
        raise AssertionError("the work ended its own row")

    async def fail_running(self, at: str) -> int | Failure:
        raise AssertionError("the work failed the rows")

    async def drop_ended_before(self, at: str) -> int | Failure:
        raise AssertionError("the work dropped rows")


class Tries:
    """The made-up loop of `Trying`, whose candidate is suggested, on a link."""

    def __init__(self, tmp_path: Path) -> None:
        self.kit = Trying(tmp_path)
        self.link: Linked = linked(
            tmp_path, self.kit.bench.clock, self.kit.improvement_parts()
        )
        self.steps = _Steps()
        self.progress = Progress("op-1", LongWork(self.steps, FakeClock(), SignalHub()))

    def params(self, config: str | None = None) -> CandidateTryParams:
        config = self.kit.candidate if config is None else config
        found = run(
            candidate_get(self.link.context, CandidateGetParams(candidate=config))
        )
        assert isinstance(found, CandidateGetReturns), found
        return CandidateTryParams(
            candidate=config,
            candidate_rev=found.candidate.candidate_rev,
            request_id="try-1",
        )

    def plan(self, params: CandidateTryParams) -> object:
        return run(candidate_try(self.link.context, params, "client"))

    def worked(self) -> JsonValue | Refusal | Failure:
        """Plan a try of the kit's candidate, and run its work to its end."""
        plan = self.plan(self.params())
        assert isinstance(plan, Plan) and isinstance(plan.way, Started), plan
        work = plan.way.work

        async def to_its_end() -> JsonValue | Refusal | Failure:
            return await work(self.progress)

        return asyncio.run(to_its_end())


def stored_with(kit: Trying, steps: int) -> str:
    """Store the candidate's settings with `steps` steps a run, and give its id."""
    settings = kit.bench.candidate.with_name(f"steps-{steps}.toml")
    text = kit.bench.candidate.read_text()
    settings.write_text(text.replace("max_steps = 1", f"max_steps = {steps}"))
    return kit.put(settings)


@pytest.fixture
def tries(tmp_path: Path) -> Tries:
    return Tries(tmp_path)


def test_a_try_asks_for_presence_showing_the_change_and_the_limits(
    tries: Tries,
) -> None:
    kit = tries.kit
    params = tries.params()
    _, lines = asked(tries.link.act("candidate.try", params), "strong")
    texts = [text for text, _ in lines]
    assert texts[0] == (
        "Try the change to the skill read-first: the gate on the bench's tasks,"
        " then, if it passes, a rollout beside and then in place of your jobs."
    )
    assert texts[1] == "Your text now:" and lines[2][1] == "you"
    assert texts[3] == "The candidate's text:" and lines[4][1] == "model"
    assert texts[2] != texts[4]
    assert texts[5].startswith("It spends from this month's limits: $")
    assert texts[5].endswith(
        " is spent, and 1 of 4 uses of the held-out tasks are used."
    )
    # Nothing ran yet.
    assert kit.experiments() == [EARLIER]


def test_a_try_of_a_candidate_that_moved_since_you_saw_it_is_refused(
    tries: Tries,
) -> None:
    kit = tries.kit
    params = tries.params()
    kit.append(gate_passed(kit.candidate, kit.active))
    refused(tries.plan(params), "changed_since_shown")


def test_a_try_while_another_is_in_rollout_is_refused(tries: Tries) -> None:
    kit = tries.kit
    kit.append(candidate(THIRD, kit.active), gate_passed(THIRD, kit.active))
    refused(tries.plan(tries.params()), "another_in_rollout")


@pytest.mark.parametrize(
    "setting", ["held_out_uses_per_month = 1", "machine_hours = 1"]
)
def test_a_try_once_a_limit_is_used_up_is_loop_limit(
    tries: Tries, setting: str
) -> None:
    kit = tries.kit
    if setting.startswith("held_out"):
        kit.set_setting("held_out_uses_per_month", 1)
    else:
        # Two run sets of trials of half an hour less two seconds, each
        # starting a second apart, use the hour exactly.
        kit.bench.trial_ms = 30 * 60_000 - 2_000
        kit.run_aa("loop-made-up-long")
        text = kit.settings.read_text()
        kit.settings.write_text(text.replace("[loop]\n", f"[loop]\n{setting}\n", 1))
    refused(tries.plan(tries.params()), "loop_limit")


def test_a_candidate_with_no_tasks_of_its_kind_or_of_another_config_is_bad_request(
    tries: Tries,
) -> None:
    kit = tries.kit
    third = stored_with(kit, 2)
    kit.append(unmeasured_candidate(third, kit.active))
    found = refused(tries.plan(tries.params(third)), "bad_request")
    assert "no bench tasks of its kind" in found.message.text
    # Once you put another config in use, the kit's candidate is of the old.
    kit.append(override(third, kit.active))
    found = refused(tries.plan(tries.params()), "bad_request")
    assert "made from another config" in found.message.text


def test_a_candidate_you_withdrew_is_bad_request(tries: Tries) -> None:
    tries.kit.append(withdrawn(tries.kit.candidate, "you"))
    found = refused(tries.plan(tries.params()), "bad_request")
    assert "was withdrawn" in found.message.text


def test_a_candidate_that_is_not_there_is_no_such(tries: Tries) -> None:
    params = tries.params()
    params = CandidateTryParams(
        candidate=THIRD, candidate_rev=params.candidate_rev, request_id="try-2"
    )
    refused(tries.plan(params), "no_such")


def test_the_work_runs_the_try_and_gives_the_candidate_as_it_ends(
    tries: Tries,
) -> None:
    kit = tries.kit
    found = tries.worked()
    assert isinstance(found, dict), found
    assert (found["id"], found["stage"]) == (kit.candidate, "gate_passed")
    assert kit.gate_passed().body.candidate == kit.candidate
    # Each line the try said is the work's line, in order.
    lines = tries.steps.lines
    assert lines[0].startswith(f"Planned {kit.names()[0]}: ")
    assert lines[-1] == (
        f"Candidate {kit.candidate[:12]} passed the gate on both sets. Its rollout"
        " starts with a shadow of your jobs."
    )


def test_a_try_you_asked_to_stop_runs_no_experiment(tries: Tries) -> None:
    kit = tries.kit
    tries.progress.ask_cancel()
    found = tries.worked()
    assert isinstance(found, Refusal) and found.reason == "bad_request"
    assert found.message.text == STOPPED
    assert tries.steps.lines[-1] == STOPPED
    assert kit.experiments() == [EARLIER]
    assert not any(isinstance(row, MoveRow) for row in kit.rows())


def test_a_try_stopped_by_a_limit_used_up_fails_as_loop_limit(tries: Tries) -> None:
    kit = tries.kit
    jobs = kit.bench.jobs
    dev_side = f"{kit.names()[0]}--candidate"

    def used_meanwhile(job: Job) -> None:
        # Another use of the held-out set elsewhere, while the dev set runs.
        if job.run_set == dev_side:
            kit.set_setting("held_out_uses_per_month", 1)

    jobs.when_run = used_meanwhile
    found = tries.worked()
    assert isinstance(found, Refusal) and found.reason == "loop_limit"
    assert found.message.text == "The held-out set has been used 1 times this month."
