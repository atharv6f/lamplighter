"""The loop's candidates on the link: the list, one with its evidence, the ready one."""

import dataclasses
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.app.link.candidates import (
    candidate_get,
    candidate_list,
    candidates_ready,
)
from lamplighter.app.link.wire_improvement import ImprovementParts
from lamplighter.ports import Event, Failure, ReportRow, RolloutRow
from lamplighter.ports.owner_records import (
    AttentionEntry,
    CandidateGetParams,
    CandidateGetReturns,
    CandidateListParams,
    CandidateListReturns,
)
from tests.link.act_kit import Linked, linked, refused, run
from tests.question_kit import acted, asks, put, scene_of, send
from tests.rollout_kit import (
    FOURTH,
    LATER,
    SECOND,
    THIRD,
    candidate,
    gate_passed,
    promoted,
    report,
    shadow,
    share,
    withdrawn,
)
from tests.test_loop_try import Trying
from tests.test_shadow_run import rehearsed

# A rehearsal's session and its real run's, as a shadow report names them.
REHEARSAL = "made-up-rehearsal"
REAL = "made-up-real-run"


class _Logged(InMemoryEventLog):
    """An event log that gives one rehearsal's events for its session."""

    def __init__(self, events: tuple[Event, ...]) -> None:
        super().__init__({}, 1_000_000)
        self.events = events

    async def read(self, session_id: str, after_seq: int) -> tuple[Event, ...]:
        return self.events if session_id == REHEARSAL else ()


class Candidates:
    """The made-up loop of `Trying`, whose candidate is suggested, on a link."""

    def __init__(self, tmp_path: Path) -> None:
        self.kit = Trying(tmp_path)
        self.link: Linked = linked(
            tmp_path, self.kit.bench.clock, ImprovementParts(self.kit.read)
        )

    def list(self, ended: bool | None = None) -> CandidateListReturns:
        found = run(candidate_list(self.link.context, CandidateListParams(ended=ended)))
        assert isinstance(found, CandidateListReturns), found
        return found

    def get(self, config: str) -> object:
        return run(
            candidate_get(self.link.context, CandidateGetParams(candidate=config))
        )

    def ready(self) -> tuple[AttentionEntry, ...]:
        found = run(candidates_ready(self.link.context))
        assert not isinstance(found, Failure), found
        return tuple(found)

    def in_share(self) -> None:
        """Move the kit's candidate through the gate and shadow into share."""
        config, active = self.kit.candidate, self.kit.active
        passed = report(config, "shadow")
        self.kit.append(
            gate_passed(config, active),
            shadow(config),
            passed,
            share(config, passed.row_id),
        )


@pytest.fixture
def candidates(tmp_path: Path) -> Candidates:
    return Candidates(tmp_path)


def _rollout_ending_in_use(config: str, parent: str) -> list[RolloutRow]:
    passed = report(config, "shadow")
    shared = report(config, "share")
    return [
        candidate(config, parent),
        gate_passed(config, parent),
        shadow(config),
        passed,
        share(config, passed.row_id),
        shared,
        promoted(config, shared.row_id),
    ]


def test_the_list_puts_the_trial_first_then_the_suggested_and_those_put_in_use(
    candidates: Candidates,
) -> None:
    kit = candidates.kit
    kit.append(*_rollout_ending_in_use(THIRD, kit.active))
    kit.append(candidate(FOURTH, THIRD), gate_passed(FOURTH, THIRD), withdrawn(FOURTH))
    kit.append(candidate(SECOND, THIRD), gate_passed(SECOND, THIRD))
    found = candidates.list()
    stages = [(one.id, one.stage) for one in found.candidates]
    assert stages == [
        (SECOND, "gate_passed"),
        (kit.candidate, "suggested"),
        (THIRD, "promoted"),
    ]
    # The ended come last, only when asked for.
    ended = candidates.list(ended=True).candidates
    assert [(one.id, one.stage) for one in ended] == [*stages, (FOURTH, "withdrawn")]
    assert found.rev == candidates.link.mark("improvement")


def test_in_a_group_the_newest_comes_first(candidates: Candidates) -> None:
    kit = candidates.kit
    kit.append(candidate(THIRD, kit.active))
    ids = [one.id for one in candidates.list().candidates]
    assert ids == [THIRD, kit.candidate]


def test_one_candidate_shows_its_whole_change_and_the_same_record(
    candidates: Candidates,
) -> None:
    kit = candidates.kit
    found = candidates.get(kit.candidate)
    assert isinstance(found, CandidateGetReturns), found
    [listed] = candidates.list().candidates
    assert found.candidate == listed
    # The text replaced is your config's; the new one is the proposer's.
    assert found.before is not None and found.before.source == "you"
    assert found.after.source == "model"
    assert found.before.text != found.after.text
    assert (found.gate, found.reports, found.moves) == ((), (), ())


def test_a_candidate_no_row_names_is_no_such(candidates: Candidates) -> None:
    refused(candidates.get(THIRD), "no_such")


def test_a_shadow_report_counts_what_its_rehearsals_wanted(
    candidates: Candidates,
) -> None:
    kit = candidates.kit
    config = kit.candidate
    shadow_report = report(config, "shadow")
    body = dataclasses.replace(shadow_report.body, runs=(REHEARSAL, REAL))
    kit.append(
        gate_passed(config, kit.active),
        shadow(config),
        dataclasses.replace(shadow_report, body=body),
    )
    wanted = acted(
        scene_of(asks(put("notes", "made-up"), send("notes: made-up"))), rehearsed
    )
    link = candidates.link
    link.context = dataclasses.replace(link.context, log=_Logged(wanted))
    found = candidates.get(config)
    assert isinstance(found, CandidateGetReturns), found
    [counted] = found.reports
    assert counted.wanted == 2
    # The count is no part of the candidate's mark, which the list gives
    # without reading any log.
    [listed] = candidates.list().candidates
    assert found.candidate.candidate_rev == listed.candidate_rev


def test_a_candidate_waits_for_your_yes_once_its_share_report_is_within_limits(
    candidates: Candidates,
) -> None:
    kit = candidates.kit
    candidates.in_share()
    assert candidates.ready() == ()
    # The report is written after the candidate's other rows.
    shared = dataclasses.replace(report(kit.candidate, "share"), at=LATER)
    kit.append(shared)
    [entry] = candidates.ready()
    assert (entry.kind, entry.candidate, entry.since) == (
        "candidate_ready",
        kit.candidate,
        shared.at,
    )
    assert entry.id == f"candidate_ready:{kit.candidate}"
    assert entry.line.source == "harness"
    assert "read-first" in entry.line.text


def test_a_share_report_out_of_limits_needs_nothing_from_you(
    candidates: Candidates,
) -> None:
    candidates.in_share()
    out: ReportRow = report(candidates.kit.candidate, "share", why="worse")
    candidates.kit.append(out)
    assert candidates.ready() == ()


def test_a_loop_that_does_not_read_is_refused_and_needs_nothing_from_you(
    tmp_path: Path,
) -> None:
    gone = Failure(
        kind="invalid_input",
        effect="none",
        message="bench/bench.toml: made-up problem.",
        source="bench_settings",
    )
    kit = Trying(tmp_path)
    link = linked(tmp_path, kit.bench.clock, ImprovementParts(lambda: gone))
    found = run(candidate_list(link.context, CandidateListParams()))
    assert refused(found, "bad_request").message.text == gone.message
    assert run(candidates_ready(link.context)) == ()


def test_with_no_loop_wired_nothing_needs_you(tmp_path: Path) -> None:
    link = linked(tmp_path, Trying(tmp_path).bench.clock)
    assert run(candidates_ready(link.context)) == ()
