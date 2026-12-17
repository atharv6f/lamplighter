"""What the rollout's tick reads and writes through, and how it writes a row."""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from lamplighter.app.config import Instance
from lamplighter.core import RolloutRule
from lamplighter.ports import (
    Clock,
    EventLog,
    Failure,
    IdSource,
    Inbox,
    JobLedger,
    MoveBody,
    MoveRow,
    NoticeBody,
    NoticeRow,
    ReportBody,
    ReportRow,
    Rollout,
    RolloutLedger,
    utc_text,
)

# The failures of an append that are the ledger's rules refusing the row,
# not the store failing: logged, and the tick goes on.
_REFUSED = ("conflict", "invalid_input")
_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class RolloutParts:
    """What the rollout is read from, written to and told through.

    `rule` is the rollout's rule from the checkout, or why it could not be
    read, in which case no rollout moves. `code_revision` is the service's
    own. `tell` sends a service notice to Telegram, and gives the failure
    when Telegram did not take it. `zone` gives yours now, for the times a
    notice names. `instance` is the service's, for the commands a notice
    tells you to type: a notice the trial sends names the trial's.
    `waits()` says whether the wait is switched on in the settings now:
    while it is off, a candidate only waits for your yes.
    """

    rollout: RolloutLedger
    jobs: JobLedger
    inbox: Inbox
    log: EventLog
    clock: Clock
    ids: IdSource
    code_revision: str
    rule: RolloutRule | Failure
    tell: Callable[[str], Awaitable[Failure | None]]
    zone: Callable[[], ZoneInfo]
    instance: Instance
    waits: Callable[[], bool]


async def append_move(
    parts: RolloutParts, body: MoveBody, notice: str
) -> Failure | None:
    """Append the service's move, then send its notice.

    A move the ledger refuses is logged and sends nothing. A kill between
    the row and its notice loses the notice.
    """
    row = MoveRow(
        kind="move",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        by="service",
        code_revision=parts.code_revision,
        body=body,
    )
    failed = await parts.rollout.append(row)
    if failed is not None and failed.kind in _REFUSED:
        _log.warning("The rollout's %s was refused: %s", body.stage, failed.message)
        return None
    if failed is not None:
        return failed
    # A notice Telegram did not take is lost, as after a kill: the move
    # stands either way.
    await parts.tell(notice)
    return None


async def append_report(
    parts: RolloutParts, body: ReportBody
) -> ReportRow | None | Failure:
    """Append the service's report and give its row, or None when it was refused.

    A refusal is logged.
    """
    row = ReportRow(
        kind="report",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        by="service",
        code_revision=parts.code_revision,
        body=body,
    )
    failed = await parts.rollout.append(row)
    if failed is not None and failed.kind in _REFUSED:
        _log.warning(
            "The rollout's %s report was refused: %s", body.stage, failed.message
        )
        return None
    return row if failed is None else failed


async def append_notice(parts: RolloutParts, body: NoticeBody) -> Failure | None:
    """Append the row of the wait's notice, which Telegram has taken.

    A refusal is logged.
    """
    row = NoticeRow(
        kind="notice",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        by="service",
        code_revision=parts.code_revision,
        body=body,
    )
    failed = await parts.rollout.append(row)
    if failed is not None and failed.kind in _REFUSED:
        _log.warning("The rollout's wait notice was refused: %s", failed.message)
        return None
    return failed


def ran_out(clock: Clock, rollout: Rollout, rule: RolloutRule) -> bool:
    """Say whether the stage has gone on for the rule's most days."""
    since = datetime.fromisoformat(rollout.stage_since)
    return clock.now() - since >= timedelta(days=rule.stage_max_days)
