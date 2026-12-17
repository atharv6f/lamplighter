"""The wait: its notice once Telegram takes it, then the promotion it makes."""

import asyncio
import logging
from datetime import UTC, datetime

import pytest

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

# Two days after the ticker's clock, at 20:00 UTC on the kit's day: 21:00
# in Paris, the zone the kit gives you.
ENDS = "2026-12-01T20:00:00.000Z"
TOLD = (
    f"Candidate {SHOWN} will be promoted at 21:00 on 2026-12-01 unless you type"
    " lamplighter loop withdraw at the Mac."
)


def waiting_rule() -> RolloutRule:
    """A rule whose wait applies from the first promotion, for 48 hours."""
    return share_rule(promotions_before_wait=0, promotion_wait_hours=48)


def reported(rollout: Rollout) -> ReportRow:
    """Settle enough runs within limits, tick once, and give the share report."""
    settled(rollout, PASS_MINE, PASS_LIVE, PASS_MINE, PASS_LIVE)
    assert tick(rollout) is None
    (made,) = share_reports(rollout)
    return made


def notices(rollout: Rollout) -> list[NoticeBody]:
    return [row.body for row in rollout.rows() if isinstance(row, NoticeRow)]


def promotions(rollout: Rollout) -> list[PromotedMove]:
    return [
        row.body
        for row in rollout.rows()
        if isinstance(row, MoveRow) and isinstance(row.body, PromotedMove)
    ]


def test_the_wait_s_notice_names_its_end_in_your_zone_and_is_sent_once() -> None:
    rollout = in_share(waiting_rule())
    report = reported(rollout)
    assert rollout.told == [TOLD]
    assert notices(rollout) == [
        NoticeBody(candidate=SECOND, report=report.row_id, promote_after=ENDS)
    ]
    assert tick(rollout) is None
    assert (len(notices(rollout)), rollout.told) == (1, [TOLD])
    assert promotions(rollout) == []


def test_the_wait_ends_on_the_minute_after_the_rule_s_hours() -> None:
    rollout = in_share(waiting_rule())
    rollout.clock.wall = datetime(2026, 11, 29, 20, 0, 0, 1000, tzinfo=UTC)
    reported(rollout)
    (made,) = notices(rollout)
    assert made.promote_after == "2026-12-01T20:01:00.000Z"
    assert "promoted at 21:01 on 2026-12-01" in rollout.told[0]


def test_a_notice_telegram_did_not_take_is_sent_again_at_the_next_tick() -> None:
    rollout = in_share(waiting_rule())
    rollout.tell_failures = [GONE]
    reported(rollout)
    # No row, so the wait has not started.
    assert (notices(rollout), rollout.told) == ([], [])
    assert tick(rollout) is None
    assert rollout.told == [TOLD]
    (made,) = notices(rollout)
    assert made.promote_after == ENDS


def test_a_notice_taken_but_not_written_is_sent_again(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # As after a kill between the send and its row: told, and no row.
    again = in_share(waiting_rule())
    settled(again, PASS_MINE, PASS_LIVE, PASS_MINE, PASS_LIVE)
    again.ledger.notice_failure = GONE
    assert tick(again) == GONE
    assert (len(share_reports(again)), notices(again)) == (1, [])
    again.ledger.notice_failure = None
    assert tick(again) is None
    assert again.told == [TOLD, TOLD]
    assert len(notices(again)) == 1
    # A refused notice is logged, and the tick goes on.
    refused = in_share(waiting_rule())
    settled(refused, PASS_MINE, PASS_LIVE, PASS_MINE, PASS_LIVE)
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
