"""The wait: its notice, the wait from when you were first shown it, the promotion."""

import asyncio
import logging
from datetime import UTC, datetime

import pytest

from lamplighter.app.link import Told
from lamplighter.app.rollout_notices import promoted_by_wait_notice, ready_notice
from lamplighter.core import RolloutRule
from lamplighter.ports import (
    Approval,
    Failure,
    MoveRow,
    NoticeBody,
    NoticeRow,
    PromotedMove,
    ReportRow,
    rollout_state,
)
from tests.rollout_kit import SECOND, withdrawn
from tests.test_rollout_ticker import GONE, Rollout
from tests.test_share_stage import (
    PASS_LIVE,
    PASS_MINE,
    SHOWN,
    in_share,
    settled,
    share_reports,
    share_rule,
    tick,
)

# You are first shown the notice on the ticker's clock, and the wait's 48
# hours end two days later.
SHOWN_AT = "2026-11-29T20:00:00.000Z"
ENDS = "2026-12-01T20:00:00.000Z"
TOLD = (
    f"Candidate {SHOWN} will be promoted 48 hours after you first see this,"
    " unless you type lamplighter loop withdraw at the Mac."
)
EPISODE = f"{SECOND} wait"


def waiting_rule() -> RolloutRule:
    """A rule whose wait applies from the first promotion, for 48 hours."""
    return share_rule(promotions_before_wait=0, promotion_wait_hours=48)


def written(rollout: Rollout) -> ReportRow:
    """Settle enough runs within limits, tick once, and give the share report."""
    settled(rollout, PASS_MINE, PASS_LIVE, PASS_MINE, PASS_LIVE)
    assert tick(rollout) is None
    (made,) = share_reports(rollout)
    return made


def reported(rollout: Rollout) -> ReportRow:
    """Write the share report, show you its notice, and tick to start the wait."""
    made = written(rollout)
    rollout.shown[EPISODE] = SHOWN_AT
    assert tick(rollout) is None
    return made


def notices(rollout: Rollout) -> list[NoticeBody]:
    return [row.body for row in rollout.rows() if isinstance(row, NoticeRow)]


def promotions(rollout: Rollout) -> list[PromotedMove]:
    return [
        row.body
        for row in rollout.rows()
        if isinstance(row, MoveRow) and isinstance(row.body, PromotedMove)
    ]


def test_the_wait_s_notice_needs_you_and_is_told_once_for_its_episode() -> None:
    rollout = in_share(waiting_rule())
    written(rollout)
    assert rollout.telling.asked == [
        (
            "tell",
            Told(
                kind="improvement",
                text=TOLD,
                needs_you=True,
                about={"candidate": SECOND},
                episode=EPISODE,
            ),
        )
    ]


def test_the_wait_starts_only_once_you_were_shown_its_notice() -> None:
    rollout = in_share(waiting_rule())
    report = written(rollout)
    # Saved, not yet seen: no wait, and the notice is told again, which
    # its episode keeps from being saved twice.
    rollout.clock.wall = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)
    assert tick(rollout) is None
    assert (notices(rollout), rollout.told) == ([], [TOLD, TOLD])
    # Seen at 09:12 the next morning: the wait counts from then, not from
    # the report or from this tick.
    rollout.shown[EPISODE] = "2026-11-30T09:12:00.000Z"
    rollout.clock.wall = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)
    assert tick(rollout) is None
    assert notices(rollout) == [
        NoticeBody(
            candidate=SECOND,
            report=report.row_id,
            promote_after="2026-12-02T09:12:00.000Z",
        )
    ]
    # Once the wait runs, the notice is not told again.
    assert tick(rollout) is None
    assert (len(notices(rollout)), rollout.told) == (1, [TOLD, TOLD])
    assert promotions(rollout) == []


def test_the_wait_ends_on_the_minute_after_the_rule_s_hours() -> None:
    rollout = in_share(waiting_rule())
    written(rollout)
    rollout.shown[EPISODE] = "2026-11-29T20:00:00.001Z"
    assert tick(rollout) is None
    (made,) = notices(rollout)
    assert made.promote_after == "2026-12-01T20:01:00.000Z"


def test_a_notice_whose_save_failed_starts_no_wait_and_is_told_again() -> None:
    rollout = in_share(waiting_rule())
    rollout.telling.failure = GONE
    settled(rollout, PASS_MINE, PASS_LIVE, PASS_MINE, PASS_LIVE)
    # The store failed: the service ends, and the next start carries on.
    assert tick(rollout) == GONE
    assert (len(share_reports(rollout)), notices(rollout)) == (1, [])
    rollout.telling.failure = None
    assert tick(rollout) is None
    assert (rollout.told, notices(rollout)) == ([TOLD, TOLD], [])


def test_a_failed_look_for_the_receipt_is_the_tick_s_failure() -> None:
    rollout = in_share(waiting_rule())
    written(rollout)
    rollout.shown[EPISODE] = SHOWN_AT
    rollout.shown_failure = GONE
    assert tick(rollout) == GONE
    assert notices(rollout) == []
    rollout.shown_failure = None
    assert tick(rollout) is None
    (made,) = notices(rollout)
    assert made.promote_after == ENDS


def test_a_receipt_found_but_not_written_is_found_again(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # As after a kill between the look and its row: the same receipt, the
    # same end.
    again = in_share(waiting_rule())
    written(again)
    again.shown[EPISODE] = SHOWN_AT
    again.ledger.notice_failure = GONE
    assert tick(again) == GONE
    assert notices(again) == []
    again.ledger.notice_failure = None
    again.clock.wall = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)
    assert tick(again) is None
    (made,) = notices(again)
    assert made.promote_after == ENDS
    # A refused notice is logged, and the tick goes on.
    refused = in_share(waiting_rule())
    written(refused)
    refused.shown[EPISODE] = SHOWN_AT
    refused.ledger.notice_failure = Failure(
        kind="conflict", effect="none", message="Made-up refusal.", source="test"
    )
    with caplog.at_level(logging.WARNING):
        assert tick(refused) is None
    assert "The rollout's wait notice was refused: Made-up refusal." in caplog.text


def test_the_wait_promotes_the_candidate_once_its_time_has_come(
    caplog: pytest.LogCaptureFixture,
) -> None:
    rollout = in_share(waiting_rule())
    report = reported(rollout)
    rollout.clock.wall = datetime(2026, 12, 1, 19, 59, 59, tzinfo=UTC)
    with caplog.at_level(logging.WARNING):
        assert tick(rollout) is None
    assert promotions(rollout) == []
    # Not even tried, so the ledger refused nothing.
    assert "refused" not in caplog.text
    rollout.clock.wall = datetime(2026, 12, 1, 20, 0, tzinfo=UTC)
    assert tick(rollout) is None
    assert promotions(rollout) == [
        PromotedMove(
            stage="promoted",
            candidate=SECOND,
            approved_by=Approval(kind="wait", rule=None),
            report=report.row_id,
        )
    ]
    assert rollout_state(rollout.rows()).active == SECOND
    assert rollout.told == [TOLD, promoted_by_wait_notice(SECOND)]
    assert promoted_by_wait_notice(SECOND) == (
        f"Config {SHOWN} is now in use, promoted by the wait."
    )
    assert tick(rollout) is None
    assert len(promotions(rollout)) == 1


def test_a_withdrawal_before_the_wait_ends_stops_it() -> None:
    rollout = in_share(waiting_rule())
    reported(rollout)
    assert asyncio.run(rollout.ledger.append(withdrawn(SECOND))) is None
    rollout.clock.wall = datetime(2026, 12, 1, 20, 0, tzinfo=UTC)
    assert tick(rollout) is None
    assert promotions(rollout) == []
    assert rollout.told == [TOLD]


def test_with_the_wait_switched_off_a_report_within_limits_only_says_ready() -> None:
    rollout = in_share(waiting_rule())
    rollout.wait_on = False
    report = reported(rollout)
    assert not report.body.wait
    assert rollout.told == [ready_notice(SECOND, "main")]
    rollout.clock.wall = datetime(2026, 12, 1, 20, 0, tzinfo=UTC)
    assert tick(rollout) is None
    assert (notices(rollout), promotions(rollout)) == ([], [])


def test_a_wait_switched_off_while_it_runs_promotes_nothing() -> None:
    rollout = in_share(waiting_rule())
    reported(rollout)
    rollout.wait_on = False
    rollout.clock.wall = datetime(2026, 12, 1, 20, 0, tzinfo=UTC)
    assert tick(rollout) is None
    assert promotions(rollout) == []
    assert rollout.told == [TOLD]
