"""A made-up candidate in share, as the service table puts it in the store.

The store holds the config in use and a candidate made from it with one
more skill, and the rollout's rows from the one to the other in share,
with its share report within limits, before the first process. The
report says whether the wait may promote the candidate. Every row the
service or an app's act appends after them is counted.
"""

import asyncio
import sqlite3
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from lamplighter.adapters import CountingIds, FileConfigStore
from lamplighter.app.bench_settings import read_rollout_rule
from lamplighter.app.config import Config
from lamplighter.app.config_record import config_record
from lamplighter.app.main import rollout_ledger
from lamplighter.app.stored_configs import configs_folder
from lamplighter.ports import (
    Failure,
    MoveRow,
    NoticeRow,
    RolloutRow,
    ShareMove,
)
from lamplighter.ports.json_value import JsonObject
from tests.config_kit import SKILL, with_skill
from tests.rollout_kit import (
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

# Where the candidate's one more skill is written in your folder once it
# is in use.
SKILL_FILE = "skills/read-first/SKILL.md"


@dataclass(frozen=True, slots=True)
class InShare:
    """A candidate in share before the first process, its report within limits.

    With `waits`, the report lets the wait promote it, and the settings
    switch the wait on: the service tells you, and the wait starts from
    when an app first shows you the notice. Without, nothing goes in use
    until you promote it in an app.
    """

    waits: bool


def put_in_share(config: Config, play: InShare) -> str:
    """Store the candidate and the config in use, and the rows up to its share report.

    Give the candidate's id.
    """
    record = config_record(config)
    active = _stored(config, record)
    made = _stored(config, with_skill(record))
    _append(config, _in_share(active, made, play))
    return made


def world_configs(store_dir: str) -> FileConfigStore:
    """Give the store's configs, where the made-up config in use may be stored.

    Its models take made-up answers, which the real check refuses, so
    this store takes every record.
    """
    return FileConfigStore(configs_folder(store_dir), _taken, CountingIds("tmp"))


def _taken(record: JsonObject) -> Failure | None:
    del record
    return None


def _stored(config: Config, record: JsonObject) -> str:
    found = asyncio.run(world_configs(config.store.dir).put(record))
    assert isinstance(found, str), found
    return found


def _in_share(active: str, made: str, play: InShare) -> list[RolloutRow]:
    # From the config in use to the candidate in share, as the loop's
    # commands and the service append them.
    shadow_report = report(made, "shadow")
    shared = move(
        ShareMove(
            stage="share",
            candidate=made,
            approved_by=by_rule("shadow_report"),
            report=shadow_report.row_id,
            share_permille=200,
        ),
        revision=REVISION,
    )
    return [
        override(active, None),
        candidate(made, active),
        gate_passed(made, active, revision=REVISION, by="service"),
        shadow(made, revision=REVISION),
        shadow_report,
        shared,
        report(made, "share", wait=play.waits),
    ]


def _append(config: Config, rows: Sequence[RolloutRow]) -> None:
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


def written_wrong(own_dir: Path, killed: bool) -> list[str]:
    """Each way your folder breaks the promotion's write of the candidate's skill.

    With no kill the skill is written. A kill between the promotion's row
    and its write leaves the write owed, as the next `config` or `loop`
    command does it, so after a kill the file may be missing, but it is
    never anything but the candidate's text.
    """
    path = own_dir / SKILL_FILE
    if not path.exists():
        return [] if killed else [f"rollout: {SKILL_FILE} was not written"]
    if path.read_text() != SKILL:
        return [f"rollout: {SKILL_FILE} is not the candidate's text"]
    return []
