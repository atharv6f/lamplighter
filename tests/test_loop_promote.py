"""`loop promote`, `loop show` and `loop list`: a candidate seen, then put in use."""

import asyncio
import dataclasses
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path

import pytest

from lamplighter.app.candidate_screen import FROM_OUTSIDE
from lamplighter.app.loop_commands import show_candidate
from lamplighter.app.loop_promote import NEEDS_TERMINAL, UNMEASURED_REASON
from lamplighter.ports import (
    Approval,
    CandidateRow,
    Failure,
    FailureKind,
    MoveRow,
    OverrideRow,
    PromotedMove,
    Proposer,
    RolloutRow,
    rollout_state,
    utc_text,
)
from tests.rollout_kit import (
    AT,
    BY_HAND,
    CASE,
    LATER,
    OTHER_REVISION,
    REVISION,
    candidate,
    gate_passed,
    in_share,
    notice,
    override,
    promoted,
    report,
    reverted,
    shadow,
    tag,
    withdrawn,
)
from tests.test_folder_writes import NEW_SKILL, SKILL, SKILL_FILE
from tests.test_loop_revert import Back, Refusing, WrittenThenFailed
from tests.test_loop_try import Trying

YOU = Approval(kind="you", rule=None)


@pytest.fixture
def back(tmp_path: Path) -> Back:
    kit = Back(tmp_path)
    # The rows of the rollout kit are at its own code revision.
    kit.revision = REVISION
    return kit


def ready(back: Back) -> RolloutRow:
    """Put the new config in share with a share report within limits, and give it."""
    own = back.own
    share_report = report(own.new, "share")
    back.add(*in_share(own.new, own.old), share_report)
    return share_report


def refused(back: Back, *words: str) -> str:
    """Run a promotion that must change nothing, and give what it said."""
    rows = back.rows()
    assert back.run(*words) == 1
    assert back.rows() == rows
    assert back.own.text(SKILL_FILE) == SKILL
    return back.errors.getvalue()


def test_a_candidate_ready_is_promoted_on_your_yes(back: Back) -> None:
    own = back.own
    share_report = ready(back)
    assert back.run("promote", own.new[:8]) == 0, back.errors.getvalue()
    row = back.rows()[-1]
    assert isinstance(row, MoveRow) and isinstance(row.body, PromotedMove)
    assert (row.by, row.body.approved_by, row.body.report) == (
        "you",
        YOU,
        share_report.row_id,
    )
    assert rollout_state(back.rows()).active == own.new
    assert back.asked == [f"Promote {own.new[:12]}? Type yes: "]
    assert own.text(SKILL_FILE) == NEW_SKILL
    out = back.out.getvalue()
    assert out.startswith(
        f"Candidate {own.new[:12]}, a change to the skill read-first, made by the"
        f" model made-up-model from config {own.old[:12]}.\n"
        "Reason: Made-up reason.\n"
        f"Cases: {CASE} (untagged).\n"
        f"--- {own.old[:12]}/{SKILL_FILE}\n"
    )
    # The whole file is shown, its unchanged lines too.
    assert " ---\n name: read-first\n" in out
    assert "-Read the whole of the made-up log" in out
    assert "+Read every line of the made-up log" in out
    assert "Its decision row is not in the bench's ledger." in out
    assert 'The share report: within limits. {"pairs":5}\n' in out
    assert out.endswith(
        f"Config {own.new[:12]} is now in use, promoted by you.\n"
        f"Wrote {SKILL_FILE} in your folder.\n"
    )
    back.out.truncate(0)
    back.out.seek(0)
    assert back.run("list") == 0
    assert "  promoted by you, at " in back.lines()[0]


def test_anything_but_yes_promotes_nothing(back: Back) -> None:
    ready(back)
    back.typed = "y"
    rows = back.rows()
    assert back.run("promote", back.own.new[:8]) == 1
    assert back.rows() == rows
    assert back.out.getvalue().endswith("Nothing was promoted.\n")
    assert back.own.text(SKILL_FILE) == SKILL
    back.typed = None
    assert back.run("promote", back.own.new[:8]) == 1
    assert back.rows() == rows


def test_a_promotion_needs_a_terminal(back: Back) -> None:
    ready(back)
    back.terminal = False
    assert refused(back, "promote", back.own.new[:8]) == f"{NEEDS_TERMINAL}\n"


def test_a_candidate_not_ready_is_refused_before_you_are_asked(back: Back) -> None:
    own = back.own
    back.add(*in_share(own.new, own.old))
    assert refused(back, "promote", own.new[:8]) == (
        f"{own.new[:12]} is not in share with its share report within limits."
        " See lamplighter loop show, or promote it with --override.\n"
    )
    back.add(report(own.new, "share", why="worse"))
    back.errors.truncate(0)
    back.errors.seek(0)
    assert refused(back, "promote", own.new[:8]).startswith(f"{own.new[:12]} is not")
    assert back.asked == []


def test_a_promotion_at_another_code_revision_is_refused_first(back: Back) -> None:
    ready(back)
    back.revision = "9" * 40
    assert "passed the gate at code" in refused(back, "promote", back.own.new[:8])
    assert back.asked == []


def test_an_override_promotes_a_candidate_at_any_stage(back: Back) -> None:
    own = back.own
    back.add(*in_share(own.new, own.old)[:3])
    assert (
        back.run("promote", own.new[:8], "--override", "--reason", "Made-up reason.")
        == 0
    )
    row = back.rows()[-1]
    assert isinstance(row, OverrideRow)
    body = row.body
    assert (body.config, body.previous, body.candidate) == (own.new, own.old, own.new)
    assert (body.reason, body.unmeasured, row.by) == ("Made-up reason.", False, "you")
    state = rollout_state(back.rows())
    assert (state.active, state.rollout) == (own.new, None)
    assert own.text(SKILL_FILE) == NEW_SKILL
    assert "Its last step: gate_passed" in back.out.getvalue()
    back.out.truncate(0)
    back.out.seek(0)
    assert back.run("list") == 0
    assert "  put in use by your override, at " in back.lines()[0]


def test_an_override_of_a_candidate_of_another_config_is_refused(back: Back) -> None:
    own = back.own
    third = own.stored(own.base)
    back.add(override(own.old, None), candidate(own.new, own.old))
    back.add(override(third, own.old))
    assert refused(
        back, "promote", own.new[:8], "--override", "--reason", "Made-up."
    ) == (
        f"{own.new[:12]} was made from another config. Propose it again from the"
        " one in use.\n"
    )


def unmeasured_candidate(config: str, parent: str) -> CandidateRow:
    row = candidate(config, parent)
    agent = Proposer(
        kind="agent",
        model="made-up-model",
        input_tokens=0,
        output_tokens=0,
        micro_dollars=0,
    )
    body = dataclasses.replace(
        row.body, proposer=agent, failure_type=None, unmeasured=True, cases=()
    )
    return dataclasses.replace(row, body=body)


def test_an_agents_skill_with_no_type_is_promoted_unmeasured(back: Back) -> None:
    own = back.own
    back.add(override(own.old, None), unmeasured_candidate(own.new, own.old))
    assert refused(
        back, "promote", own.new[:8], "--override", "--reason", "Made-up."
    ) == (
        f"{own.new[:12]} has no bench tasks of its kind. Promote it with"
        " --unmeasured.\n"
    )
    assert back.run("promote", own.new[:8], "--unmeasured") == 0
    row = back.rows()[-1]
    assert isinstance(row, OverrideRow)
    assert (row.body.unmeasured, row.body.reason) == (True, UNMEASURED_REASON)
    assert "made by the agent" in back.out.getvalue()
    assert "Cases: none.\n" in back.out.getvalue()
    assert "It has not passed the gate." in back.out.getvalue()


def test_a_measured_candidate_is_not_promoted_unmeasured(back: Back) -> None:
    own = back.own
    back.add(override(own.old, None), candidate(own.new, own.old))
    assert refused(back, "promote", own.new[:8], "--unmeasured") == (
        f"{own.new[:12]} can be measured. Promote it with --override, or put it"
        " through the gate.\n"
    )


def test_a_withdrawal_while_you_look_promotes_nothing(back: Back) -> None:
    own = back.own
    ready(back)
    # The service's row lands after the screen is read and before the
    # command's own row.
    back.racing([withdrawn(own.new, "tripwire")])
    assert back.run("promote", own.new[:8]) == 1
    assert back.errors.getvalue() == (
        f"Candidate {own.new[:12]} left rollout while you looked: withdrawn,"
        " tripwire. Nothing was promoted.\n"
    )
    assert own.text(SKILL_FILE) == SKILL


def test_a_promotion_by_the_wait_while_you_look_is_said(back: Back) -> None:
    own = back.own
    back.add(*in_share(own.new, own.old))
    share_report = report(own.new, "share", wait=True)
    back.add(share_report, notice(own.new, share_report.row_id, AT))
    wait = Approval(kind="wait", rule=None)
    back.racing([promoted(own.new, share_report.row_id, wait, at=LATER)])
    assert back.run("promote", own.new[:8]) == 1
    assert back.errors.getvalue() == (
        f"Candidate {own.new[:12]} was promoted by the wait while you looked.\n"
    )


def test_the_screen_says_a_candidate_from_outside_and_its_case_types(
    back: Back,
) -> None:
    own = back.own
    back.add(
        override(own.old, None),
        candidate(own.new, own.old, from_outside=True),
        tag(CASE),
    )
    assert asyncio.run(show_candidate(back.parts(), own.new[:8])) == 0
    out = back.out.getvalue()
    assert f"{FROM_OUTSIDE}\n" in out
    assert f"Cases: {CASE} (read-before-write).\n" in out
    assert out.endswith("It has not passed the gate.\n")
    assert back.rows()[-1].kind == "tag"


def test_show_refuses_a_candidate_it_cannot_name(back: Back) -> None:
    back.add(override(back.own.old, None))
    assert back.refused("show", "0" * 8) == f"No candidate {'0' * 8}.\n"


def test_the_screen_reads_the_gates_decisions_from_the_bench(tmp_path: Path) -> None:
    kit = Trying(tmp_path)
    assert kit.tried() == 0, kit.said()
    kit.out.truncate(0)
    kit.out.seek(0)
    assert asyncio.run(show_candidate(kit.parts(), kit.candidate[:8])) == 0
    lines = kit.out.getvalue().splitlines()
    dev, held_out = kit.names()
    assert any(
        line.startswith("Dev set: keep, ")
        and line.endswith(f" down, 0 the same, in {dev}.")
        for line in lines
    ), lines
    assert any(
        line.startswith("Held-out set: keep, 16 tasks up, 0 down")
        and line.endswith(f"in {held_out}.")
        for line in lines
    ), lines
    assert any(line.startswith("Guard: down by 0 on the dev set") for line in lines)
    assert lines[-1].startswith("Its last step: gate_passed, at ")


def test_list_gives_each_candidate_and_how_far_it_got(back: Back) -> None:
    own = back.own
    third = own.stored(own.base)
    back.add(*in_share(own.new, own.old), withdrawn(own.new, "tripwire"))
    back.add(unmeasured_candidate(third, own.old))
    assert back.run("list") == 0, back.errors.getvalue()
    assert back.lines() == [
        f"{own.new[:12]}  read-before-write  skill  read-first  model  withdrawn,"
        f" tripwire, at {AT}",
        f"{third[:12]}  untyped  skill  read-first  agent  stored",
    ]
    # A later tag takes the place of an earlier one.
    retyped = tag(None, of=third)
    retyped = dataclasses.replace(
        retyped, body=dataclasses.replace(retyped.body, failure_type="made-up-type")
    )
    back.add(tag(None, of=third), retyped)
    back.out.truncate(0)
    back.out.seek(0)
    assert back.run("list") == 0
    assert back.lines()[1].startswith(f"{third[:12]}  made-up-type  skill")


def show(back: Back) -> str:
    """Give the screen of the new config's candidate."""
    assert asyncio.run(show_candidate(back.parts(), back.own.new[:8])) == 0
    return back.out.getvalue()


def test_the_screen_says_a_candidate_you_made(back: Back) -> None:
    own = back.own
    row = candidate(own.new, own.old)
    row = dataclasses.replace(row, body=dataclasses.replace(row.body, proposer=BY_HAND))
    back.add(override(own.old, None), row)
    assert show(back).startswith(
        f"Candidate {own.new[:12]}, a change to the skill read-first, made by you"
        f" from config {own.old[:12]}.\n"
    )


def test_the_screen_says_why_a_report_is_not_within_limits(back: Back) -> None:
    own = back.own
    back.add(*in_share(own.new, own.old), report(own.new, "share", why="worse"))
    assert 'The share report: not within limits, worse. {"pairs":5}\n' in show(back)


def test_the_screen_gives_only_the_reports_since_the_latest_pass(
    back: Back,
) -> None:
    own = back.own
    back.add(
        override(own.old, None),
        candidate(own.new, own.old),
        gate_passed(own.new, own.old),
        shadow(own.new),
        report(own.new, "shadow", why="worse"),
        withdrawn(own.new, "worse"),
        gate_passed(own.new, own.old, revision=OTHER_REVISION),
        shadow(own.new, revision=OTHER_REVISION),
        report(own.new, "shadow"),
    )
    out = show(back)
    assert 'The shadow report: within limits. {"pairs":5}\n' in out
    assert "not within limits" not in out


def test_a_promotion_written_though_its_answer_failed_is_done_once(
    back: Back,
) -> None:
    own = back.own
    ledger = WrittenThenFailed()
    back.rollout = ledger
    ready(back)
    ledger.failing = True
    assert back.run("promote", own.new[:8]) == 0, back.errors.getvalue()
    promotions = [
        r for r in back.rows() if isinstance(r, MoveRow) and r.body.stage == "promoted"
    ]
    assert len(promotions) == 1
    assert own.text(SKILL_FILE) == NEW_SKILL
    assert back.out.getvalue().endswith(f"Wrote {SKILL_FILE} in your folder.\n")


def test_an_override_written_though_its_answer_failed_is_done_once(
    back: Back,
) -> None:
    own = back.own
    ledger = WrittenThenFailed()
    back.rollout = ledger
    back.add(override(own.old, None), candidate(own.new, own.old))
    ledger.failing = True
    words = ("promote", own.new[:8], "--override", "--reason", "Made-up.")
    assert back.run(*words) == 0, back.errors.getvalue()
    assert [r.body.config for r in back.rows() if isinstance(r, OverrideRow)] == [
        own.old,
        own.new,
    ]
    assert own.text(SKILL_FILE) == NEW_SKILL


def test_a_failure_of_the_ledger_itself_is_said_as_it_is(back: Back) -> None:
    own = back.own
    refusing = Refusing()
    back.rollout = refusing
    ready(back)
    refusing.refusing = True
    # A row lands as the refusal is given, and the refusal is still not
    # one of the ledger's rules, so the row is not blamed.
    refusing.landing = [tag(CASE)]
    assert back.run("promote", own.new[:8]) == 1
    assert back.errors.getvalue() == "Made-up refusal.\n"
    assert own.text(SKILL_FILE) == SKILL


class Unreadable(Refusing):
    """The fake ledger, failing to be read once it has refused a row."""

    def __init__(self, kind: FailureKind) -> None:
        super().__init__(kind)
        self.refused = False

    async def append(self, row: RolloutRow) -> Failure | None:
        failed = await super().append(row)
        self.refused = failed is not None
        return failed

    async def rows(self) -> Sequence[RolloutRow] | Failure:
        if self.refused:
            return Failure(
                kind="unavailable", effect="none", message="Unread.", source="test"
            )
        return await super().rows()


def test_a_refusal_the_ledger_cannot_explain_is_its_own(back: Back) -> None:
    unreadable = Unreadable("conflict")
    back.rollout = unreadable
    ready(back)
    unreadable.refusing = True
    assert back.run("promote", back.own.new[:8]) == 1
    assert back.errors.getvalue() == "Made-up refusal.\n"


def test_a_rule_refusal_after_another_row_landed_says_so(back: Back) -> None:
    refusing = Refusing("conflict")
    back.rollout = refusing
    ready(back)
    refusing.refusing = True
    refusing.landing = [tag(CASE)]
    assert back.run("promote", back.own.new[:8]) == 1
    assert back.errors.getvalue() == (
        "Made-up refusal. Another row landed while you looked. Nothing was promoted.\n"
    )


def test_a_promotion_by_you_elsewhere_while_you_look_is_said(back: Back) -> None:
    own = back.own
    share_report = ready(back)
    back.racing([promoted(own.new, share_report.row_id, YOU, revision=REVISION)])
    assert back.run("promote", own.new[:8]) == 1
    assert back.errors.getvalue() == (
        f"Candidate {own.new[:12]} was promoted by you while you looked.\n"
    )


def test_the_row_is_stamped_with_the_time_of_your_yes(back: Back) -> None:
    ready(back)
    clock = back.bench.clock

    def answered_later(question: str) -> str:
        clock.wall += timedelta(minutes=5)
        return "yes"

    back.ask = answered_later
    asked_at = utc_text(clock.now())
    assert back.run("promote", back.own.new[:8]) == 0
    assert back.rows()[-1].at == utc_text(clock.now()) != asked_at


def test_an_override_says_it_ends_another_candidates_rollout(back: Back) -> None:
    own = back.own
    third = own.stored(own.base)
    back.add(*in_share(own.new, own.old), candidate(third, own.old))
    words = ("promote", third[:8], "--override", "--reason", "Made-up.")
    assert back.run(*words) == 0, back.errors.getvalue()
    assert (
        f"This ends the rollout of {own.new[:12]}, at share, and puts it out of"
        " use.\n" in back.out.getvalue()
    )
    assert rollout_state(back.rows()).rollout is None
    back.out.truncate(0)
    back.out.seek(0)
    assert back.run("list") == 0
    assert "  share, at " in back.lines()[0]
    assert ", then its rollout was ended by an override, at " in back.lines()[0]


def test_a_plain_promotion_says_no_rollout_ends(back: Back) -> None:
    ready(back)
    assert back.run("promote", back.own.new[:8]) == 0
    assert "This ends the rollout" not in back.out.getvalue()


@pytest.mark.parametrize(
    "words",
    [
        ("--override",),
        ("--reason", "Made-up."),
        ("--unmeasured", "--reason", "Made-up."),
    ],
)
def test_a_reason_goes_with_an_override_and_only_with_it(
    back: Back, words: tuple[str, ...]
) -> None:
    back.add(override(back.own.old, None), candidate(back.own.new, back.own.old))
    assert refused(back, "promote", back.own.new[:8], *words) == (
        "Give --override with --reason, and --reason only with it.\n"
    )


def test_list_says_a_rollout_ended_by_your_config_use(back: Back) -> None:
    own = back.own
    third = own.stored(own.base)
    back.add(*in_share(own.new, own.old))
    ended = override(third, own.old)
    back.add(ended)
    assert back.run("list") == 0
    assert back.lines()[0].endswith(
        f"  share, at {AT}, then its rollout was ended by your config use,"
        f" at {ended.at}"
    )
    # A later step of its own is said on its own.
    back.add(override(own.new, third, candidate=own.new))
    back.out.truncate(0)
    back.out.seek(0)
    assert back.run("list") == 0
    assert back.lines()[-1].endswith(f"  put in use by your override, at {AT}")


def test_list_says_nothing_more_of_a_withdrawn_candidate(back: Back) -> None:
    own = back.own
    third = own.stored(own.base)
    back.add(*in_share(own.new, own.old), withdrawn(own.new, "tripwire"))
    back.add(override(third, own.old))
    assert back.run("list") == 0
    assert back.lines()[0].endswith(f"  withdrawn, tripwire, at {AT}")


def test_list_says_a_rollout_ended_by_a_revert(back: Back) -> None:
    own = back.own
    third = own.stored(own.base)
    back.add(override(third, None), override(own.old, third))
    # The rows after the first override of a candidate in share.
    back.add(*in_share(own.new, own.old)[1:], reverted(third, own.old))
    assert back.run("list") == 0
    assert back.lines()[0].endswith(
        f"  share, at {AT}, then its rollout was ended by a revert, at {AT}"
    )


def test_list_says_a_promoted_config_reverted_away_and_back(back: Back) -> None:
    own = back.own
    share_report = ready(back)
    back.add(promoted(own.new, share_report.row_id, YOU, revision=REVISION))
    back.add(reverted(own.old, own.new))
    assert back.run("list") == 0
    assert back.lines()[0].endswith(
        f"  promoted by you, at {AT}, then out of use by a revert, at {AT}"
    )
    back.add(reverted(own.new, own.old))
    back.out.truncate(0)
    back.out.seek(0)
    assert back.run("list") == 0
    assert back.lines()[0].endswith(
        f"  promoted by you, at {AT}, then made active by a revert, at {AT}"
    )


def test_list_says_a_promotion_by_the_wait(back: Back) -> None:
    own = back.own
    back.add(*in_share(own.new, own.old))
    share_report = report(own.new, "share", wait=True)
    back.add(share_report, notice(own.new, share_report.row_id, AT))
    wait = Approval(kind="wait", rule=None)
    back.add(promoted(own.new, share_report.row_id, wait, at=LATER))
    assert back.run("list") == 0
    # The wait's promotion is written into your folder first.
    assert back.lines() == [
        f"Wrote {SKILL_FILE} in your folder.",
        f"{own.new[:12]}  read-before-write  skill  read-first  model  promoted by"
        f" the wait, at {LATER}",
    ]


def test_list_says_a_promoted_config_replaced_but_still_in_use(back: Back) -> None:
    own = back.own
    third = own.stored(own.base)
    share_report = ready(back)
    back.add(promoted(own.new, share_report.row_id, YOU, revision=REVISION))
    back.add(override(third, own.new))
    assert back.run("list") == 0
    assert back.lines()[-1].endswith(
        f"  promoted by you, at {AT}, then replaced as the active config, at {AT}"
    )
    assert own.new not in rollout_state(back.rows()).out_of_use


def test_list_says_your_config_use_of_the_candidates_own_config(back: Back) -> None:
    own = back.own
    third = own.stored(own.base)
    back.add(*in_share(own.new, own.old))
    # Your draft held the candidate's change, so it has the candidate's id.
    back.add(override(own.new, own.old))
    assert back.run("list") == 0
    assert back.lines()[-1].endswith(
        f"  share, at {AT}, then made active by your config use, at {AT}"
    )
    back.add(override(third, own.new))
    back.out.truncate(0)
    back.out.seek(0)
    assert back.run("list") == 0
    assert back.lines()[-1].endswith(
        f"  share, at {AT}, then replaced as the active config, at {AT}"
    )
