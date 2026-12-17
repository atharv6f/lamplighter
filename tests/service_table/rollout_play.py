"""A made-up candidate in share, as the service table puts it in the store.

The store holds the rollout's rows from the config in use to a candidate
in share, with its share report within limits, before the first process.
The report says whether the wait may promote the candidate. Every row
the service or an app's act appends after them is counted.
"""

import asyncio
import sqlite3
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from lamplighter.app.bench_settings import read_rollout_rule
from lamplighter.app.config import Config
from lamplighter.app.config_record import config_record
from lamplighter.app.main import rollout_ledger
from lamplighter.ports import (
    Failure,
    MoveRow,
    NoticeRow,
    RolloutRow,
    ShareMove,
    config_record_id,
)
from tests.rollout_kit import (
    SECOND,
    by_rule,
    candidate,
    gate_passed,
    move,
    override,
    report,
    shadow,
)
from tests.service_kit import REVISION
from tests.test_rollout_rule import RULE_FILE

# The candidate in share: a made-up config id.
CANDIDATE = SECOND


@dataclass(frozen=True, slots=True)
class InShare:
    """A candidate in share before the first process, its report within limits.

    With `waits`, the report lets the wait promote it, and the settings
    switch the wait on: the service tells you, and the wait starts from
    when an app first shows you the notice. Without, nothing goes in use
    until you promote it in an app.
    """

    waits: bool


def put_in_share(config: Config, play: InShare) -> None:
    """Append the rows up to the share report to the store's rollout ledger."""
    active = config_record_id(config_record(config))
    shadow_report = report(CANDIDATE, "shadow")
    shared = move(
        ShareMove(
            stage="share",
            candidate=CANDIDATE,
            approved_by=by_rule("shadow_report"),
            report=shadow_report.row_id,
            share_permille=200,
        ),
        revision=REVISION,
    )
    rows: list[RolloutRow] = [
        override(active, None),
        candidate(CANDIDATE, active),
        gate_passed(CANDIDATE, active, revision=REVISION, by="service"),
        shadow(CANDIDATE, revision=REVISION),
        shadow_report,
        shared,
        report(CANDIDATE, "share", wait=play.waits),
    ]
    ledger = rollout_ledger(config.store.dir)
    for row in rows:
        assert asyncio.run(ledger.append(row)) is None


def rows_now(store: Path) -> Sequence[RolloutRow]:
    """Give the store's rollout rows as a process would read them now.

    It is asked from inside a process's loop too, so it reads in a thread
    of its own.
    """
    with ThreadPoolExecutor(1) as pool:
        found = pool.submit(asyncio.run, rollout_ledger(str(store)).rows()).result()
    assert not isinstance(found, Failure), found
    return found


def notices_of(rows: Sequence[RolloutRow]) -> list[NoticeRow]:
    """Give each row that starts the candidate's wait."""
    return [row for row in rows if isinstance(row, NoticeRow)]


def promotions_of(rows: Sequence[RolloutRow]) -> list[MoveRow]:
    """Give each row that puts the candidate in use."""
    return [
        row for row in rows if isinstance(row, MoveRow) and row.body.stage == "promoted"
    ]


def rollout_done(store: Path, play: InShare) -> bool:
    """Say whether the candidate's wait has started, or you have promoted it."""
    rows = rows_now(store)
    return bool(notices_of(rows) if play.waits else promotions_of(rows))


def rollout_wrong(store: Path, play: InShare) -> list[str]:
    """Each way the rows break a rule: a wait started twice, a move made twice.

    The wait counts from the notice's first showing, so it ends the rule's
    hours after the first send of its rows, the only ones in the outbox.
    It has not run out by the end, so nothing is promoted while it runs.
    """
    rows = rows_now(store)
    wrong: list[str] = []
    notices, promotions = notices_of(rows), promotions_of(rows)
    if len(notices) > 1:
        wrong.append(f"rollout: the wait started {len(notices)} times")
    if notices and not _ends_after_the_wait(store, notices[0].body.promote_after):
        wrong.append(
            f"rollout: the wait ends at {notices[0].body.promote_after}, not the"
            " rule's hours after its first showing, to the minute"
        )
    if len(promotions) > 1:
        wrong.append(f"rollout: the candidate was promoted {len(promotions)} times")
    if play.waits and promotions:
        wrong.append("rollout: promoted before its wait ran out")
    return wrong


def _ends_after_the_wait(store: Path, promote_after: str) -> bool:
    # The rule's hours after the first time a row of the outbox was sent,
    # rounded up to the minute.
    with closing(sqlite3.connect(store / "state.db")) as connection:
        (first,) = connection.execute(
            "SELECT MIN(sent_at) FROM outbox WHERE sent_at IS NOT NULL"
        ).fetchone()
    if first is None:
        return False
    rule = read_rollout_rule(RULE_FILE)
    assert not isinstance(rule, Failure), rule
    earliest = datetime.fromisoformat(first) + timedelta(
        hours=rule.promotion_wait_hours
    )
    ends = datetime.fromisoformat(promote_after)
    return earliest <= ends < earliest + timedelta(minutes=1)
