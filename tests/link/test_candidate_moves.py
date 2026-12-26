"""The loop's moves on the link: a candidate promoted or withdrawn, and a go back."""

import dataclasses
from datetime import timedelta
from pathlib import Path

import pytest

from lamplighter.adapters import CountingIds
from lamplighter.app.bench_settings import ROLLOUT_RULE
from lamplighter.app.code_revision import REPO_ROOT
from lamplighter.app.link.act_runner import Plan, Written
from lamplighter.app.link.candidate_moves import candidate_promote
from lamplighter.app.link.candidates import candidate_get
from lamplighter.app.link.wire_improvement import ImprovementParts, LoopRead, OwnFolder
from lamplighter.app.loop_promote import UNMEASURED_REASON
from lamplighter.ports import (
    Approval,
    Failure,
    MoveRow,
    OverrideRow,
    PromotedMove,
    RevertedMove,
    RolloutRow,
    WithdrawnMove,
    rollout_state,
    utc_text,
)
from lamplighter.ports.owner_records import (
    CandidateGetParams,
    CandidateGetReturns,
    CandidatePromoteParams,
    CandidatePromoteReturns,
    CandidateWithdrawParams,
    ImprovementGoBackParams,
)
from tests.link.act_kit import Linked, asked, linked, present, refused, run
from tests.owner_link.own_parts import no_try
from tests.rollout_kit import (
    REVISION,
    candidate,
    gate_passed,
    in_share,
    override,
    report,
    whole_rollout,
    withdrawn,
)
from tests.test_folder_writes import NEW_SKILL, SKILL, SKILL_FILE
from tests.test_loop_promote import unmeasured_candidate
from tests.test_loop_revert import Back, Refusing, WrittenThenFailed

YOU = Approval(kind="you", rule=None)
LOOP_TABLE = "\n[loop]\nmonth_dollars = 40\nheld_out_uses_per_month = 4\nwait = false\n"


class Moves:
    """Your folder with the made-up skill, its rollout ledger, and a link on both."""

    def __init__(self, tmp_path: Path) -> None:
        self.back = Back(tmp_path)
        self.own = self.back.own
        self.clock = self.back.bench.clock
        with self.own.settings.open("a") as settings:
            settings.write(LOOP_TABLE)
        parts = ImprovementParts(
            self.read,
            OwnFolder(self.own.own, self.own.done_file),
            CountingIds("move"),
            no_try,
            REVISION,
        )
        self.link: Linked = linked(tmp_path, self.clock, parts)

    def read(self) -> LoopRead:
        # The ledger is read where the test last put it.
        return LoopRead(
            rollout=self.back.rollout,
            configs=self.own.configs,
            ledger=None,
            rule_file=REPO_ROOT / ROLLOUT_RULE,
            settings_file=self.own.settings,
            clock=self.clock,
        )

    def ready(self) -> RolloutRow:
        """Put the new config in share with its share report within limits."""
        share_report = report(self.own.new, "share")
        self.back.add(*in_share(self.own.new, self.own.old), share_report)
        return share_report

    def rev(self, config: str) -> str:
        found = run(
            candidate_get(self.link.context, CandidateGetParams(candidate=config))
        )
        assert isinstance(found, CandidateGetReturns), found
        return found.candidate.candidate_rev

    def promote(self, not_measured: bool = False) -> CandidatePromoteParams:
        config = self.own.new
        return CandidatePromoteParams(
            candidate=config,
            candidate_rev=self.rev(config),
            not_measured=not_measured,
            request_id="promote-1",
        )

    def confirmed(
        self, call: str, params: CandidatePromoteParams | ImprovementGoBackParams
    ) -> object:
        """Run `call`, check it asks for your presence, and give it with it."""
        confirm, _ = asked(self.link.act(call, params), "strong")
        return self.link.act(
            call, dataclasses.replace(params, confirm=present(confirm))
        )

    def unchanged(self, call: str, params: object, reason: str) -> None:
        """Check `call` is refused for `reason` and leaves the rows and folder."""
        rows = self.back.rows()
        refused(self.link.act(call, params), reason)
        assert self.back.rows() == rows
        assert self.own.text(SKILL_FILE) == SKILL

    def last(self) -> RolloutRow:
        return self.back.rows()[-1]


@pytest.fixture
def moves(tmp_path: Path) -> Moves:
    return Moves(tmp_path)


def test_a_candidate_ready_is_promoted_on_your_presence(moves: Moves) -> None:
    own = moves.own
    share_report = moves.ready()
    params = moves.promote()
    _, lines = asked(moves.link.act("candidate.promote", params), "strong")
    assert lines == [
        (
            "The change to the skill read-first goes in use for every later run,"
            f" as candidate {own.new[:12]}.",
            "harness",
        )
    ]
    assert own.text(SKILL_FILE) == SKILL
    moves.clock.wall += timedelta(minutes=1)
    done = moves.confirmed("candidate.promote", params)
    assert done == {"active": own.new, "at_pos": 0}
    row = moves.last()
    assert isinstance(row, MoveRow) and isinstance(row.body, PromotedMove)
    assert (row.by, row.body.approved_by, row.body.report) == (
        "you",
        YOU,
        share_report.row_id,
    )
    assert (row.code_revision, row.at) == (REVISION, utc_text(moves.clock.now()))
    assert rollout_state(moves.back.rows()).active == own.new
    assert own.text(SKILL_FILE) == NEW_SKILL
    # The writes are marked done, so a file you put back is left as you put it.
    assert own.done_file.read_text() == row.row_id


def test_a_promotion_of_a_candidate_changed_since_you_saw_it_is_refused(
    moves: Moves,
) -> None:
    own = moves.own
    moves.back.add(*in_share(own.new, own.old))
    # You saw it before its share report was in.
    params = moves.promote()
    moves.back.add(report(own.new, "share"))
    moves.unchanged("candidate.promote", params, "changed_since_shown")


@pytest.mark.parametrize("within_limits", [True, False])
def test_a_candidate_whose_trial_is_not_done_within_limits_is_not_promoted(
    moves: Moves, within_limits: bool
) -> None:
    own = moves.own
    moves.back.add(*in_share(own.new, own.old))
    if not within_limits:
        moves.back.add(report(own.new, "share", why="worse"))
    moves.unchanged("candidate.promote", moves.promote(), "stage_not_done")


def test_a_candidate_that_is_not_there_is_no_such(moves: Moves) -> None:
    moves.ready()
    params = dataclasses.replace(moves.promote(), candidate="f" * 64)
    moves.unchanged("candidate.promote", params, "no_such")
    withdraw = CandidateWithdrawParams(candidate="f" * 64, request_id="w1")
    moves.unchanged("candidate.withdraw", withdraw, "no_such")


def test_an_agents_skill_with_no_type_is_put_in_use_not_measured(
    moves: Moves,
) -> None:
    own = moves.own
    moves.back.add(override(own.old, None), unmeasured_candidate(own.new, own.old))
    plain = moves.promote()
    moves.unchanged("candidate.promote", plain, "stage_not_done")
    params = moves.promote(not_measured=True)
    _, lines = asked(moves.link.act("candidate.promote", params), "strong")
    assert [text for text, _ in lines][1:] == ["Not measured."]
    done = moves.confirmed("candidate.promote", params)
    assert done == {"active": own.new, "at_pos": 0}
    row = moves.last()
    assert isinstance(row, OverrideRow)
    body = row.body
    assert (body.config, body.previous, body.candidate) == (own.new, own.old, own.new)
    assert (body.unmeasured, body.reason, body.approved_by) == (
        True,
        UNMEASURED_REASON,
        YOU,
    )
    assert (row.by, row.code_revision) == ("you", REVISION)
    assert own.text(SKILL_FILE) == NEW_SKILL


def test_a_measured_candidate_or_one_of_another_config_is_not_put_in_use_unmeasured(
    moves: Moves,
) -> None:
    own = moves.own
    moves.back.add(override(own.old, None), candidate(own.new, own.old))
    params = moves.promote(not_measured=True)
    said = refused(moves.link.act("candidate.promote", params), "bad_request")
    assert "bench tasks of its kind" in said.message.text
    third = own.stored(own.base)
    moves.back.add(override(third, own.old))
    params = moves.promote(not_measured=True)
    said = refused(moves.link.act("candidate.promote", params), "bad_request")
    assert "made from another config" in said.message.text
    assert own.text(SKILL_FILE) == SKILL


def test_putting_one_in_use_unmeasured_says_it_ends_another_rollout(
    moves: Moves,
) -> None:
    own = moves.own
    third = own.stored(own.base)
    moves.back.add(
        override(own.old, None),
        unmeasured_candidate(own.new, own.old),
        candidate(third, own.old),
        gate_passed(third, own.old),
    )
    _, lines = asked(
        moves.link.act("candidate.promote", moves.promote(not_measured=True)),
        "strong",
    )
    assert lines[-1] == (
        f"This ends the rollout of candidate {third[:12]}, at gate_passed, and"
        " puts it out of use.",
        "harness",
    )


def test_a_promotion_repeated_after_a_kill_before_its_note_is_not_done_twice(
    moves: Moves,
) -> None:
    moves.ready()
    params = moves.promote()
    # The row and the folder are written, and the act is killed before the
    # runner notes it.
    plan = run(candidate_promote(moves.link.context, params, "client"))
    assert isinstance(plan, Plan) and isinstance(plan.way, Written), plan
    write = plan.way.write

    async def killed_before_the_note() -> object:
        return await write()

    written = run(killed_before_the_note())
    assert written == CandidatePromoteReturns(active=moves.own.new, at_pos=0)
    rows = moves.back.rows()
    refused(moves.link.act("candidate.promote", params), "changed_since_shown")
    assert moves.back.rows() == rows


def test_a_promotion_written_though_its_answer_failed_is_done_once(
    moves: Moves,
) -> None:
    ledger = WrittenThenFailed()
    moves.back.rollout = ledger
    moves.ready()
    params = moves.promote()
    ledger.failing = True
    done = moves.confirmed("candidate.promote", params)
    assert done == {"active": moves.own.new, "at_pos": 0}
    promotions = [row for row in moves.back.rows() if isinstance(row, MoveRow)]
    assert [row.body.stage for row in promotions][-1:] == ["promoted"]
    assert sum(row.body.stage == "promoted" for row in promotions) == 1
    assert moves.own.text(SKILL_FILE) == NEW_SKILL


def test_a_row_that_lands_first_and_breaks_a_rule_refuses_the_promotion(
    moves: Moves,
) -> None:
    moves.ready()
    params = moves.promote()
    moves.back.racing([withdrawn(moves.own.new, "tripwire")])
    found = moves.confirmed("candidate.promote", params)
    refused(found, "changed_since_shown")
    assert moves.own.text(SKILL_FILE) == SKILL


def test_a_failure_of_the_ledger_itself_is_a_fault(moves: Moves) -> None:
    refusing = Refusing()
    moves.back.rollout = refusing
    moves.ready()
    params = moves.promote()
    refusing.refusing = True
    found = moves.confirmed("candidate.promote", params)
    assert isinstance(found, Failure) and found.message == "Made-up refusal."
    assert moves.own.text(SKILL_FILE) == SKILL


def test_the_candidate_in_rollout_is_withdrawn_with_a_press(moves: Moves) -> None:
    own = moves.own
    moves.back.add(*in_share(own.new, own.old))
    params = CandidateWithdrawParams(candidate=own.new, request_id="w1")
    # It takes power away, so the press in the app is the whole yes.
    assert moves.link.act("candidate.withdraw", params) == {"at_pos": 0}
    row = moves.last()
    assert isinstance(row, MoveRow) and isinstance(row.body, WithdrawnMove)
    assert (row.by, row.body.approved_by, row.body.why) == ("you", YOU, "you")
    assert (row.body.candidate, row.code_revision) == (own.new, REVISION)
    # Once withdrawn, another withdrawal is done with nothing written.
    rows = moves.back.rows()
    again = dataclasses.replace(params, request_id="w2")
    assert moves.link.act("candidate.withdraw", again) == {"at_pos": 0}
    assert moves.back.rows() == rows


def test_a_candidate_that_waits_for_its_trial_is_withdrawn(moves: Moves) -> None:
    own = moves.own
    moves.back.add(override(own.old, None), candidate(own.new, own.old))
    params = CandidateWithdrawParams(candidate=own.new, request_id="w1")
    assert moves.link.act("candidate.withdraw", params) == {"at_pos": 0}
    row = moves.last()
    assert isinstance(row, MoveRow) and isinstance(row.body, WithdrawnMove)
    assert (row.body.candidate, row.body.why) == (own.new, "you")
    assert rollout_state(moves.back.rows()).active == own.old


def test_a_candidate_in_use_is_not_withdrawn(moves: Moves) -> None:
    own = moves.own
    moves.back.add(*whole_rollout(own.new, own.old))
    params = CandidateWithdrawParams(candidate=own.new, request_id="w1")
    moves.unchanged("candidate.withdraw", params, "bad_request")


def test_a_withdrawal_that_another_made_first_is_done(moves: Moves) -> None:
    own = moves.own
    moves.back.add(*in_share(own.new, own.old))
    moves.back.racing([withdrawn(own.new, "tripwire")])
    params = CandidateWithdrawParams(candidate=own.new, request_id="w1")
    assert moves.link.act("candidate.withdraw", params) == {"at_pos": 0}
    whys = [
        row.body.why
        for row in moves.back.rows()
        if isinstance(row, MoveRow) and isinstance(row.body, WithdrawnMove)
    ]
    assert whys == ["tripwire"]


def test_going_back_puts_the_config_before_in_use_and_your_folder_back(
    moves: Moves,
) -> None:
    own = moves.own
    moves.back.add(*whole_rollout(own.new, own.old))
    own.put_file(SKILL_FILE, NEW_SKILL)
    params = ImprovementGoBackParams(to=own.old, request_id="g1")
    _, lines = asked(moves.link.act("improvement.go_back", params), "strong")
    assert lines == [
        (f"Config {own.old[:12]} comes back in use for every later run.", "harness"),
        (f"Config {own.new[:12]} is out of use for good.", "harness"),
    ]
    done = moves.confirmed("improvement.go_back", params)
    assert done == {"active": own.old, "at_pos": 0}
    row = moves.last()
    assert isinstance(row, MoveRow) and isinstance(row.body, RevertedMove)
    assert (row.body.to, row.body.leaves, row.body.approved_by) == (
        own.old,
        own.new,
        YOU,
    )
    assert (row.by, row.code_revision) == ("you", REVISION)
    assert own.text(SKILL_FILE) == SKILL


def test_going_back_to_a_config_that_is_not_the_one_before_is_refused(
    moves: Moves,
) -> None:
    own = moves.own
    moves.back.add(override(own.old, None))
    params = ImprovementGoBackParams(to=own.new, request_id="g1")
    moves.unchanged("improvement.go_back", params, "changed_since_shown")
    moves.back.add(override(own.new, own.old))
    moves.unchanged("improvement.go_back", params, "changed_since_shown")


def test_going_back_says_it_ends_the_rollout(moves: Moves) -> None:
    own = moves.own
    third = own.stored(own.base)
    moves.back.add(
        override(own.old, None),
        override(third, own.old),
        candidate(own.new, third),
        gate_passed(own.new, third),
    )
    params = ImprovementGoBackParams(to=own.old, request_id="g1")
    _, lines = asked(moves.link.act("improvement.go_back", params), "strong")
    assert lines[-1] == (
        f"This ends the rollout of candidate {own.new[:12]}.",
        "harness",
    )


def test_going_back_from_a_config_whose_text_cannot_be_read_is_a_fault(
    moves: Moves,
) -> None:
    own = moves.own
    # The config the loop put in use is not in the store, so the folder
    # cannot be put back from it.
    moves.back.add(*whole_rollout("f" * 64, own.old))
    params = ImprovementGoBackParams(to=own.old, request_id="g1")
    assert isinstance(moves.confirmed("improvement.go_back", params), Failure)
