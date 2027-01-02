"""The loop at a glance, and its own settings: `improvement.get` and `improvement.set`.

Both read what the `loop` commands read, from where `LoopRead` says,
built afresh at each call: the rollout's rows, the bench's book, the
rollout rule in the checkout and the `[loop]` table of the settings file.
Nothing of the loop is held in memory, so a change of the table, by this
call or by hand, is in force at the loop's next step with no restart.

What a handler expects to fail, and what each becomes:
- The bench's settings, its book, the rollout rule or the `[loop]` table
  do not read: `bad_request`, with the line that says why. Nothing
  changes. The contract has no reason meant for a file you broke by hand
  yet; these move to it once it has one.
- A month's limit that is not whole dollars, or a limit below 1:
  `bad_request`.
- The rollout's rows cannot be read: the service's own store failed, a
  fault.
"""

import dataclasses
import hashlib
import math
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.bench_settings import read_rollout_rule
from lamplighter.app.candidate_records import (
    all_moves,
    candidate_evidence,
    candidate_record,
)
from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.app.link.wire_improvement import ImprovementParts, LoopRead
from lamplighter.app.loop_settings import (
    MICRO_DOLLARS,
    LoopSettings,
    read_loop_settings,
    with_loop_settings,
)
from lamplighter.app.settings_file import settings_text
from lamplighter.app.settings_write import NotTaken, write_settings
from lamplighter.core import (
    RolloutRule,
    held_out_counts,
    month_machine_seconds,
    month_of,
    month_spend,
)
from lamplighter.core.link import Difference
from lamplighter.core.link.loop_lines import loop_lines
from lamplighter.ports import (
    CandidateRow,
    Failure,
    LedgerRow,
    RolloutRow,
    RolloutState,
    canonical_json,
    rollout_state,
    to_plain,
    utc_text,
)
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    Candidate,
    CollectionName,
    ImprovementGetParams,
    ImprovementGetReturns,
    ImprovementSetParams,
    ImprovementSetReturns,
    LoopLimits,
    WaitRule,
)

# An hour of machine time, in the seconds the book's run sets give.
_HOUR_SECONDS = 3600


@dataclass(frozen=True)
class LoopNow:
    """What the loop's calls read: where from, both ledgers, the rule and settings.

    `month` is the UTC month now, as `YYYY-MM`, which the limits count in.
    """

    read: LoopRead
    rows: Sequence[RolloutRow]
    ledger: Sequence[LedgerRow]
    rule: RolloutRule
    settings: LoopSettings
    month: str


async def loop_now(parts: ImprovementParts) -> LoopNow | Refusal | Failure:
    """Read what the loop is now, or say which part of it does not read."""
    read = parts.read()
    if isinstance(read, Failure):
        return _unreadable(read.message)
    rows = await read.rollout.rows()
    if isinstance(rows, Failure):
        return rows
    ledger = () if read.ledger is None else await read.ledger.rows()
    if isinstance(ledger, Failure):
        return _unreadable(ledger.message)
    rule = read_rollout_rule(read.rule_file)
    if isinstance(rule, Failure):
        return _unreadable(rule.message)
    settings = read_loop_settings(read.settings_file)
    if isinstance(settings, str):
        return _unreadable(settings)
    month = month_of(utc_text(read.clock.now()))
    return LoopNow(read, rows, ledger, rule, settings, month)


def improvement_mark(now: LoopNow) -> str:
    """Give the mark of the `improvement` collection: it moves when any answer does.

    Both ledgers are only ever added to, so their lengths and last rows
    stand for all their rows. The month is in it, as the month's limits
    start again from nothing at its turn.
    """
    kept: list[JsonValue] = [
        len(now.rows),
        now.rows[-1].row_id if now.rows else None,
        len(now.ledger),
        now.ledger[-1].row_id if now.ledger else None,
        to_plain(now.rule),
        to_plain(now.settings),
        now.month,
    ]
    return _hashed(kept)


async def improvement_get(
    context: LinkContext, params: ImprovementGetParams
) -> ImprovementGetReturns | Refusal | Failure:
    """Give the config in use, the candidate in rollout, the limits, wait and moves."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    now = await loop_now(context.own.get(ImprovementParts))
    if not isinstance(now, LoopNow):
        return now
    state = rollout_state(now.rows)
    return ImprovementGetReturns(
        active=state.active,
        go_back_to=state.revert_to,
        in_rollout=_in_rollout(now, state),
        limits=loop_limits(now),
        wait=WaitRule(
            on=now.settings.wait,
            after_promotions=now.rule.promotions_before_wait,
            hours=now.rule.promotion_wait_hours,
            streak=state.streak,
        ),
        moves=all_moves(now.rows),
        rev=improvement_mark(now),
        at_pos=at_pos,
    )


def loop_limits(now: LoopNow) -> LoopLimits:
    """Give the month's limits and what is used of each, as `loop try` counts them.

    Machine time used is given in whole hours, a part of an hour as a
    whole one, so a trial that ran shows at once.
    """
    settings = now.settings
    seconds = month_machine_seconds(now.ledger, now.month)
    uses = held_out_counts(now.ledger, now.month, now.rule.refresh_new_tasks)
    return LoopLimits(
        month_cost=settings.month_dollars * MICRO_DOLLARS,
        month_spent=month_spend(now.ledger, now.rows, now.month),
        held_out_uses=settings.held_out_uses_per_month,
        held_out_used=uses.this_month,
        machine_hours=settings.machine_hours,
        machine_hours_used=math.ceil(seconds / _HOUR_SECONDS),
        # Trials do not yet wait for the Mac to be idle and on power.
        only_idle_on_power=False,
    )


def _in_rollout(now: LoopNow, state: RolloutState) -> Candidate | None:
    rollout = state.rollout
    if rollout is None:
        return None
    found = next(
        row
        for row in now.rows
        if isinstance(row, CandidateRow) and row.body.candidate == rollout.candidate
    )
    evidence = candidate_evidence(now.rows, now.ledger, rollout.candidate)
    return candidate_record(now.rows, state, found, evidence)


async def improvement_set(
    context: LinkContext, params: ImprovementSetParams, client: str
) -> Plan | Refusal | Failure:
    """Plan the change of the loop's settings given, each checked first.

    Settings already as asked are no change: a repeat after a kill finds
    them so, and writes nothing.
    """
    del client
    refused = _refused(params)
    if refused is not None:
        return refused
    now = await loop_now(context.own.get(ImprovementParts))
    if not isinstance(now, LoopNow):
        return now
    was = now.settings
    asked = _asked(was, params)
    differences = _differences(was, asked)
    return Plan(
        way=Written(
            _writer(now.read.settings_file, asked) if differences else _unchanged
        ),
        state=_hashed(to_plain(was)),
        differences=differences,
        statement=loop_lines(differences),
    )


def _refused(params: ImprovementSetParams) -> Refusal | None:
    cost = params.month_cost
    if cost is not None and (cost < MICRO_DOLLARS or cost % MICRO_DOLLARS):
        return refusal("bad_request", "month_cost must be whole dollars, at least one.")
    if params.machine_hours is not None and params.machine_hours < 1:
        return refusal("bad_request", "machine_hours must be 1 or more.")
    if params.only_idle_on_power:
        return refusal(
            "bad_request",
            "Running trials only while the Mac is idle and on power is not built yet.",
        )
    return None


def _asked(was: LoopSettings, params: ImprovementSetParams) -> LoopSettings:
    # Only the fields given change.
    cost = params.month_cost
    given = {
        "wait": params.wait_on,
        "month_dollars": None if cost is None else cost // MICRO_DOLLARS,
        "machine_hours": params.machine_hours,
    }
    return dataclasses.replace(
        was, **{name: value for name, value in given.items() if value is not None}
    )


def _differences(was: LoopSettings, asked: LoopSettings) -> tuple[Difference, ...]:
    names = ("wait", "month_dollars", "machine_hours")
    return tuple(
        Difference(name, getattr(was, name), getattr(asked, name))
        for name in names
        if getattr(was, name) != getattr(asked, name)
    )


async def _unchanged() -> ImprovementSetReturns:
    # Settings already as asked: nothing is written.
    return ImprovementSetReturns(at_pos=0)


def _writer(
    path: Path, asked: LoopSettings
) -> Callable[[], Awaitable[ImprovementSetReturns | Refusal | Failure]]:
    # The write the act makes: the settings file's `[loop]` table, read
    # again at the write so a hand edit of another table since the plan is
    # kept.
    async def write() -> ImprovementSetReturns | Refusal | Failure:
        try:
            text = settings_text(path)
        except (OSError, UnicodeDecodeError) as error:
            return _unreadable(f"{path} could not be read: {error}.")
        changed = with_loop_settings(text, asked)
        if isinstance(changed, Failure):
            return _unreadable(changed.message)
        place = write_settings(path, changed)
        if isinstance(place, NotTaken):
            return _unreadable(place.line)
        if isinstance(place, Failure):
            return place
        return ImprovementSetReturns(at_pos=0)

    return write


def _unreadable(line: str) -> Refusal:
    # A part of the loop you can fix by hand does not read. See the module's
    # docstring for why this is `bad_request` for now.
    return refusal("bad_request", line)


def _hashed(value: JsonValue) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


async def _improvement_rev(context: LinkContext) -> str | Failure:
    # A part that does not read has a mark of its own words, so a fix of it
    # moves the mark. With no parts wired, the collection reads as empty.
    parts = context.own.find(ImprovementParts)
    if parts is None:
        return _hashed(None)
    now = await loop_now(parts)
    if isinstance(now, Refusal):
        return _hashed(now.message.text)
    if isinstance(now, Failure):
        return now
    return improvement_mark(now)


READS: Mapping[str, ReadHandler] = {"improvement.get": improvement_get}

ACTS: Mapping[str, ActRow] = {"improvement.set": ActRow(handler=improvement_set)}

MARKS: Mapping[CollectionName, MarkOf] = {"improvement": _improvement_rev}
