"""`candidate.try`: a candidate's trial, run as long work you can watch and stop.

The act checks what it can before anything is spent: the candidate as you
saw it, no other in rollout, and the month's limits. Then long work runs
`loop try`'s own work, built as the command builds it, and each line the
try says is the work's line. A try runs the bench for hours and calls
programs that block, so it runs in a thread of its own with its own event
loop, and the service's own loop goes on answering. A stop you ask for is
looked at before each experiment, where what ran so far is whole; a try
asked for again carries on from it, as after a kill.

What a handler expects to fail, and what each becomes:
- A part of the loop does not read: `bad_request`, as in `improvement.py`.
- The candidate named is not one: `no_such`. It moved since you saw it:
  `changed_since_shown`.
- Another candidate is in rollout: `another_in_rollout`.
- The month's dollars, held-out uses or machine time are used up:
  `loop_limit`.
- A candidate made from another config, withdrawn before it was tried, or
  with no bench tasks of its kind: `bad_request`.
- The try itself stops on a refusal of its own: the work fails, with the
  try's last line. Its reason is `loop_limit` when a limit is now used up,
  and `bad_request` otherwise, as the contract has no reason for the rest.
- The rollout's rows cannot be read: the service's own store failed, a
  fault.
"""

import asyncio
import io
import threading
from collections.abc import Callable, Mapping

from lamplighter.app.candidate_records import (
    candidate_evidence,
    candidate_record,
    changed_texts,
    proposer_source,
)
from lamplighter.app.config_files import config_files
from lamplighter.app.link.act_runner import ActRow, Plan, Started
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.improvement import LoopNow, loop_limits, loop_now
from lamplighter.app.link.long_work import Progress, Work
from lamplighter.app.link.wire_improvement import ImprovementParts
from lamplighter.app.loop_try import SHOWN, candidate_type, try_candidate
from lamplighter.core.link import Difference, marked
from lamplighter.core.link.levels_loop import VERSION
from lamplighter.ports import (
    CandidateRow,
    Failure,
    rollout_state,
    withdrawn_untried,
)
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    CandidateTryParams,
    LoopLimits,
    MarkedText,
)
from lamplighter.ports.owner_wire import to_wire

_NO_SUCH = "No candidate has that id."
_CHANGED = "It changed since you saw it. Look again."
_MICRO_DOLLARS = 1_000_000


async def candidate_try(
    context: LinkContext, params: CandidateTryParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a candidate's trial: the gate on both sets of tasks, then its rollout."""
    del client
    parts = context.own.get(ImprovementParts)
    now = await loop_now(parts)
    if not isinstance(now, LoopNow):
        return now
    found = next(
        (
            row
            for row in now.rows
            if isinstance(row, CandidateRow) and row.body.candidate == params.candidate
        ),
        None,
    )
    if found is None:
        return refusal("no_such", _NO_SUCH)
    state = rollout_state(now.rows)
    evidence = candidate_evidence(now.rows, now.ledger, found.body.candidate)
    record = candidate_record(now.rows, state, found, evidence)
    if record.candidate_rev != params.candidate_rev:
        return refusal("changed_since_shown", _CHANGED)
    refused = _cannot_try(now, found)
    if refused is not None:
        return refused
    statement = await _try_lines(now, found)
    if isinstance(statement, Failure):
        return statement
    return Plan(
        way=Started(_tried(parts, found.body.candidate)),
        state=record.candidate_rev,
        statement=statement,
        differences=(Difference(VERSION, None, found.body.candidate),),
    )


def _cannot_try(now: LoopNow, found: CandidateRow) -> Refusal | None:
    # The refusals `loop try` gives before it spends, that the app can
    # name. The rest, such as a checkout at other code, the try gives.
    state = rollout_state(now.rows)
    shown = found.body.candidate[:SHOWN]
    if state.rollout is not None:
        return refusal(
            "another_in_rollout",
            f"Candidate {state.rollout.candidate[:SHOWN]} is in rollout. One at"
            " a time.",
        )
    if found.body.parent != state.active:
        return refusal(
            "bad_request",
            f"Candidate {shown} was made from another config. Propose it again"
            " from the one in use.",
        )
    if withdrawn_untried(now.rows, found.body.candidate):
        return refusal("bad_request", f"Candidate {shown} was withdrawn.")
    if candidate_type(now.rows, found) is None:
        return refusal(
            "bad_request", f"Candidate {shown} has no bench tasks of its kind."
        )
    used_up = _used_up(loop_limits(now))
    if used_up is not None:
        return refusal("loop_limit", used_up)
    return None


def _used_up(limits: LoopLimits) -> str | None:
    # A try spends before each experiment, so any limit used up stops it
    # before its first.
    if limits.month_spent >= limits.month_cost:
        return "This month's dollars for the loop are spent."
    if limits.held_out_used >= limits.held_out_uses:
        return "This month's uses of the held-out tasks are used."
    hours, used = limits.machine_hours, limits.machine_hours_used or 0
    if hours is not None and used >= hours:
        return "This month's machine time for the loop is used."
    return None


async def _try_lines(
    now: LoopNow, found: CandidateRow
) -> tuple[MarkedText, ...] | Failure:
    # The whole change, as the candidate's own difference, then what the
    # trial spends from the month's limits.
    body = found.body
    parent = await now.read.configs.get(body.parent)
    if isinstance(parent, Failure):
        return parent
    changed = await now.read.configs.get(body.candidate)
    if isinstance(changed, Failure):
        return changed
    before, after = changed_texts(
        config_files(parent), config_files(changed), proposer_source(found)
    )
    surface = body.surface.replace("_", " ")
    limits = loop_limits(now)
    opening = marked(
        f"Try the change to the {surface} {body.target}: the gate on the"
        " bench's tasks, then, if it passes, a rollout beside and then in"
        " place of your jobs.",
        "harness",
    )
    # A new file has no text of yours that it replaces.
    yours = () if before is None else (marked("Your text now:", "harness"), before)
    return (
        opening,
        *yours,
        marked("The candidate's text:", "harness"),
        after,
        marked(_spend_line(limits), "harness"),
    )


def _spend_line(limits: LoopLimits) -> str:
    spent = limits.month_spent / _MICRO_DOLLARS
    cost = limits.month_cost // _MICRO_DOLLARS
    line = (
        f"It spends from this month's limits: ${spent:.2f} of ${cost} is spent,"
        f" and {limits.held_out_used} of {limits.held_out_uses} uses of the"
        " held-out tasks are used."
    )
    if limits.machine_hours is not None:
        line += (
            f" {limits.machine_hours_used} of {limits.machine_hours} hours of"
            " machine time are used."
        )
    return line


def _tried(parts: ImprovementParts, candidate: str) -> Work:
    async def work(progress: Progress) -> JsonValue | Refusal | Failure:
        loop = asyncio.get_running_loop()
        said: asyncio.Queue[str | None] = asyncio.Queue()
        stream = _Lines(lambda line: loop.call_soon_threadsafe(said.put_nowait, line))
        built = parts.trying(stream, lambda: progress.cancel_asked)
        if isinstance(built, Failure):
            return refusal("bad_request", built.message)
        told = asyncio.ensure_future(_told(said, progress))
        code = await _in_thread(lambda: asyncio.run(try_candidate(built, candidate)))
        said.put_nowait(None)
        last = await told
        return await _ended(parts, candidate, code, last)

    return work


async def _told(said: "asyncio.Queue[str | None]", progress: Progress) -> str | None:
    # Each line the try says becomes the work's line, until the try ends.
    last: str | None = None
    while (line := await said.get()) is not None:
        last = line
        await progress.step(None, None, line)
    return last


async def _ended(
    parts: ImprovementParts, candidate: str, code: int, last: str | None
) -> JsonValue | Refusal | Failure:
    # A try that did its job, whatever its outcome, gives the candidate as
    # it ends; one that stopped on a refusal gives the refusal.
    now = await loop_now(parts)
    if not isinstance(now, LoopNow):
        return now
    if code != 0:
        line = last or "The try stopped."
        used_up = _used_up(loop_limits(now))
        return refusal("bad_request" if used_up is None else "loop_limit", line)
    found = next(
        row
        for row in now.rows
        if isinstance(row, CandidateRow) and row.body.candidate == candidate
    )
    state = rollout_state(now.rows)
    evidence = candidate_evidence(now.rows, now.ledger, candidate)
    return to_wire(candidate_record(now.rows, state, found, evidence))


async def _in_thread(run: Callable[[], int]) -> int:
    # The thread is a daemon, so a service that ends does not wait hours
    # for a try: a try is carried on from what it saved, as after a kill.
    loop = asyncio.get_running_loop()
    done: asyncio.Future[int] = loop.create_future()

    def body() -> None:
        try:
            code = run()
        except BaseException as error:
            # A raise is a bug: the loop raises it in the work, and the
            # service ends on it as on any other.
            _hand_over(loop, done.set_exception, error)
            return
        _hand_over(loop, done.set_result, code)

    threading.Thread(target=body, name="candidate-try", daemon=True).start()
    return await done


def _hand_over[T](
    loop: asyncio.AbstractEventLoop, give: Callable[[T], None], value: T
) -> None:
    # The service's loop is closed once the service ended: then no one
    # waits for the try, and there is nothing to give.
    try:
        loop.call_soon_threadsafe(give, value)
    except RuntimeError:
        return


class _Lines(io.StringIO):
    """A text stream that gives each whole line written to it to `say`.

    The try and its bench say everything with `print`, so each line ends
    whole.
    """

    def __init__(self, say: Callable[[str], object]) -> None:
        super().__init__()
        self._say = say
        self._part = ""
        # The bench may write from the worker threads it runs jobs in.
        self._lock = threading.Lock()

    def write(self, text: str) -> int:
        with self._lock:
            *whole, self._part = (self._part + text).split("\n")
        for line in whole:
            self._say(line)
        return len(text)


ACTS: Mapping[str, ActRow] = {"candidate.try": ActRow(handler=candidate_try)}
