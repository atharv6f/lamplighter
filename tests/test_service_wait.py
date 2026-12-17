"""In the running service, the wait starts only from a notice you were shown."""

import asyncio
import dataclasses
from datetime import datetime, timedelta
from pathlib import Path

from lamplighter.app.bench_settings import read_rollout_rule
from lamplighter.app.heartbeat_file import HEARTBEAT_FILE
from lamplighter.app.service import run_service
from lamplighter.app.ticker import TICK_S
from lamplighter.ports import Failure, NoticeRow, RolloutRow
from tests.rollout_kit import candidate, gate_passed, report, shadow, share
from tests.service_kit import (
    REVISION,
    Served,
    ended,
    sent_starting,
    served,
    stop_politely,
    until_in_time,
)
from tests.test_rollout_rule import RULE_FILE
from tests.test_service_run_config import append, own_id, stored_variant


def waiting(made: Served) -> str:
    """Put a stored variant in share with a share report that has the wait."""
    variant = stored_variant(made)
    passed = report(variant, "shadow")
    append(
        made,
        candidate(variant, own_id(made)),
        gate_passed(variant, own_id(made), revision=REVISION),
        shadow(variant, revision=REVISION),
        passed,
        share(variant, passed.row_id, revision=REVISION),
        report(variant, "share", wait=True),
    )
    return variant


def notice_rows(made: Served) -> list[RolloutRow]:
    rows = asyncio.run(made.parts.rollout.rows())
    assert not isinstance(rows, Failure), rows
    return [row for row in rows if isinstance(row, NoticeRow)]


async def until_told(made: Served, text: str) -> int:
    running = asyncio.ensure_future(run_service(made.config, made.parts))
    await until_in_time(
        lambda: bool(sent_starting(made.api, text)), made.clock, "send the notice"
    )
    # Two ticks more: the rollout finds the phone's receipt at its next.
    for _ in range(2 * int(TICK_S)):
        await made.clock.advance(1.0)
        await asyncio.sleep(0.002)
    stop_politely()
    return await ended(running)


def test_the_wait_s_notice_goes_to_the_phone_and_the_wait_starts_once_sent(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    variant = waiting(made)
    before = made.clock.now()
    told = f"Candidate {variant[:8]} will be promoted 48 hours after"
    assert asyncio.run(until_told(made, told)) == 0
    after = made.clock.now()
    # Told once, though the rollout ticked more than once before it was sent.
    assert len(sent_starting(made.api, told)) == 1
    (row,) = notice_rows(made)
    assert isinstance(row, NoticeRow)
    # The wait counts from the send, which was within the run.
    rule = read_rollout_rule(RULE_FILE)
    assert not isinstance(rule, Failure), rule
    hours = timedelta(hours=rule.promotion_wait_hours)
    ends = datetime.fromisoformat(row.body.promote_after)
    assert before + hours <= ends <= after + hours + timedelta(minutes=1)


def test_the_trial_s_wait_names_the_trial_s_command(short_tmp: Path) -> None:
    made = served(short_tmp)
    service = dataclasses.replace(made.config.service, instance="trial")
    made = dataclasses.replace(
        made, config=dataclasses.replace(made.config, service=service)
    )
    variant = waiting(made)
    told = f"Candidate {variant[:8]} will be promoted"
    assert asyncio.run(until_told(made, told)) == 0
    (sent,) = sent_starting(made.api, told)
    assert sent.endswith(
        " unless you type lamplighter --config ~/lamplighter-service/trial.toml"
        " loop withdraw at the Mac."
    )


def test_a_notice_the_phone_refused_starts_no_wait(short_tmp: Path) -> None:
    made = served(short_tmp)
    waiting(made)
    made.api.refuse("sendMessage", 400, times=1000)
    assert asyncio.run(a_few_ticks(made)) == 0
    assert notice_rows(made) == []


async def a_few_ticks(made: Served) -> int:
    running = asyncio.ensure_future(run_service(made.config, made.parts))
    await until_in_time(
        lambda: (made.folder / HEARTBEAT_FILE).exists(), made.clock, "tick"
    )
    # Ticks enough for the rollout's step to have run.
    for _ in range(3 * int(TICK_S)):
        await made.clock.advance(1.0)
        await asyncio.sleep(0.002)
    stop_politely()
    return await ended(running)


def test_with_no_phone_no_wait_starts_until_the_mac_shows_it(short_tmp: Path) -> None:
    made = served(short_tmp)
    made.parts = dataclasses.replace(made.parts, telegram_token=None)
    waiting(made)
    assert asyncio.run(a_few_ticks(made)) == 0
    assert notice_rows(made) == []


def test_with_the_wait_switched_off_no_notice_is_sent(short_tmp: Path) -> None:
    made = served(short_tmp)
    made.parts = dataclasses.replace(made.parts, loop_waits=lambda: False)
    variant = waiting(made)
    assert asyncio.run(a_few_ticks(made)) == 0
    assert notice_rows(made) == []
    assert sent_starting(made.api, f"Candidate {variant[:8]}") == []
