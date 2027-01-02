"""Starts each turn of a coding session in its copy, or holds the session back."""

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import timedelta

from lamplighter.core.coding_refusal import (
    close_ended,
    end_without_copy,
    is_closed,
    refusal_end,
    refuse_rows,
    turn_away_rows,
)
from lamplighter.core.coding_spec import (
    ReviewOf,
    coding_spec,
    job_coding_spec,
    review_spec,
)
from lamplighter.core.next_move import STOPPED, EndRun, ends_the_open_run
from lamplighter.core.progress_text import open_run_id
from lamplighter.core.review_start import (
    NO_GITHUB,
    ReviewStartParts,
    prepare_review,
)
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_ending import TurnEnd
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView, view_of
from lamplighter.core.session_copy import (
    Busy,
    PrepareReview,
    asked_workspace,
    review_stopped,
    session_copy,
)
from lamplighter.core.session_privacy import sent_out_at
from lamplighter.core.turned import PAUSED, Paused
from lamplighter.core.worker_queue import ReadySessions
from lamplighter.ports import (
    RUN_STARTED,
    Event,
    Failure,
    InboxEntry,
    JsonObject,
    TestRules,
    Workspace,
    WorkspaceHandle,
    review_rules,
    utc_text,
)

# How long a session waits after each failed create in a row, as a chat
# waits after a failed send. The failure after the last ends its rows.
RETRY_AFTER = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=30))
_log = logging.getLogger(__name__)
# A create that fails so will fail the same way however often it is tried.
# A sign-in is yours to give, and no wait gives it.
_FINAL_KINDS = ("invalid_input", "conflict", "needs_user")
NO_CODE_SETTINGS = "The settings have no [code] table, so no copy can be made."
REVIEW_STOPPED = "You stopped the review before it began."
COPY_KEPT_HERE = (
    "A model on this Mac has worked in this copy since, and this chat's model isn't"
    " on this Mac. Continue the copy in a new chat, or choose a model on this Mac."
)


@dataclass(frozen=True, slots=True)
class CopyDeps:
    """What a run in one copy calls, and its executor's record of the copy's wall."""

    deps: Deps
    wall: JsonObject


@dataclass(frozen=True, slots=True)
class CopyParts:
    """How the runs of one config get the ports of a run in a copy.

    `shown(handle)` gives them for the copy a handle names, its tools
    working there behind the copy's wall, and `private(handle)` the same
    without the tool that proposes a skill, for a run that is kept here.
    Each is the config's own, as its tools are, so a run in a copy behaves
    as the config says.
    Each gives `unavailable` when the copy's tools cannot be had, as when
    its folder is gone.
    """

    shown: Callable[[WorkspaceHandle], CopyDeps | Failure]
    kept_here: Callable[[WorkspaceHandle], CopyDeps | Failure]


@dataclass(frozen=True, slots=True)
class CodingParts:
    """What a coding session's runs are built with, whatever their config.

    `rules` are each repository's test rules, by its name, and
    `review` what a review's start fetches and tests with.
    """

    workspace: Workspace
    rules: Mapping[str, TestRules]
    review: ReviewStartParts


@dataclass(frozen=True, slots=True)
class NoCoding:
    """No copy can be made for any coding session, and why, in a sentence."""

    reason: str


@dataclass(frozen=True, slots=True)
class CodingTurn:
    """A coding session's next turn in its copy: the copy, and the spec and ports."""

    workspace_id: str
    spec: RunSpec
    deps: Deps


@dataclass(frozen=True, slots=True)
class HeldBack:
    """The session takes no turn now: its copy is busy, or it could not be made."""


@dataclass(frozen=True, slots=True)
class _Asked:
    """One coding session's turn as it was asked for: its log, rows and ports."""

    session_id: str
    events: Sequence[Event]
    view: RunView
    rows: Sequence[InboxEntry]
    spec: RunSpec
    deps: Deps
    copies: CopyParts | None


@dataclass(frozen=True, slots=True)
class _Retrying:
    """A session held back by failed creates in a row.

    `stoppable` says its open run has a call open and none started, so
    a stop can end it with no copy. `review_start` says the failure was
    a review's start, so no run has started and only a stop after the
    review's first message ends it.
    """

    count: int
    stoppable: bool
    review_start: bool = False


class CodingStarts:
    """Finds each coding session's copy before its turn, as its worker carries it on.

    Callers can rely on this:

    - A session that asks for no copy is no coding session, and its turn
      is not changed.
    - A coding session's turn runs in its copy, on the coding spec, with
      the ports `CodingParts` gives for that copy: the kept ones when
      the run or the copy is kept on this Mac. The copy of a kept run is marked
      so before the turn, and your yes to send the chat out takes the mark off,
      unless a kept run worked in the copy after it. A coding job's turn, whose brief
      asked for the copy, runs on the job's coding spec, judged by the
      repository's tests. A review's turn runs on the review spec, under
      the review's test rules, and its repository must still name its
      GitHub repository: one that no longer does closes the session as a
      refused create does.
    - A turn with no run open whose rows start none, only stops and
      presses or none at all, asks for no copy and is not changed: it
      starts nothing.
    - Two open runs never hold one copy. A session whose copy another
      session's open run holds is held back, with its rows pending, until
      that run ends.
    - A create that fails with `invalid_input`, `conflict` or `needs_user`,
      as when GitHub is not connected, closes the
      session, and you are told once. With no run open, its pending rows
      are used up. An open run is ended as `failed`, `workspace`, with
      that notice, and its pending stops with it; its other rows are used
      up at the next turn. Each call of it that had started is answered
      with nothing that looks at the copy, as `end_without_copy` says.
    - Any other failed create, or tools in the copy that cannot be had,
      as when its folder is gone, holds the session back for 1, 5 and then 30
      minutes, a new message does not cut the wait short, and the fourth
      in a row closes the session as above. The count is kept in memory,
      so a restart begins it again. A stop is not held back when the
      open run has a call open and none started, as while it waits for
      your answer: it ends the run as `cancelled` with no copy, and the
      session is not closed. Any other stop waits for the copy, which
      settles a started call, or carries a whole reply to its end.
    - A review with no run yet is started first, as `prepare_review`
      does: its pull request fetched, its copy made, and the row with its
      change put. The session is then left ready, and its next pick starts
      the run in that copy. A fetch that needs your sign-in closes the
      session as a refused create does, and any other failure of the start
      is taken as a failed create. A stop sent after the review's first
      message, before its first run, closes the session as a refused
      create does, with the copy, if made, kept.
    - An open run with its end batch saved is closed with no copy.
    - With no `[code]` table, or a git that will not do, every coding
      session is closed so, with the reason `NoCoding` gives.
    - A closed session takes no more messages: each is used up with no
      run, so none starts a run outside the copy it asked for, and you are
      told of each, as it may be your chat's current session.
    - `end_processes` ends what a turn's commands left behind its copy's
      wall. When some may still run, it logs so, and the turn stands.
    - A failure of a store is returned as it is.
    """

    def __init__(self, parts: CodingParts | NoCoding, ready: ReadySessions) -> None:
        """Start with no copy held and no session held back."""
        self._parts = parts
        self._ready = ready
        # Each copy's id, and the session whose open run holds it.
        self._holders: dict[str, str] = {}
        # Each session held back by a busy copy, and the session holding it.
        self._waiting_for: dict[str, str] = {}
        # Each session held back by failed creates.
        self._failures: dict[str, _Retrying] = {}

    def note_open(self, session_id: str, events: Sequence[Event]) -> None:
        """Note the copy of a session found with a run open at the start."""
        ask = asked_workspace(events, ())
        if ask is not None and open_run_id(events) is not None:
            self._holders[ask.workspace_id] = session_id

    def holders(self) -> dict[str, str]:
        """Give each copy an open run holds, by its id, with that run's session."""
        return dict(self._holders)

    def holds_back(self, session_id: str, rows: Sequence[InboxEntry]) -> bool:
        """Say whether the session's pending rows must leave it where it is.

        A session parked after a failed create waits out its time, unless
        a stop can end its run with no copy, or ends its review before the
        review began. One whose copy is busy waits for the run that holds it.
        """
        if session_id in self._waiting_for:
            return True
        retrying = self._failures.get(session_id)
        if retrying is None or not self._ready.is_parked(session_id):
            return False
        if retrying.review_start:
            return not review_stopped(rows)
        return not (retrying.stoppable and _stop_in(rows))

    async def turn_of(
        self,
        session_id: str,
        events: Sequence[Event],
        rows: Sequence[InboxEntry],
        spec: RunSpec,
        deps: Deps,
        copies: CopyParts | None,
    ) -> CodingTurn | HeldBack | TurnEnd | None | Failure:
        """Give a session's next turn in its copy, or None for a turn not changed.

        HeldBack means no turn now. A TurnEnd is the end of the session's
        open run, made with no turn in its copy. `spec` and `deps` are the
        turn's as it would run outside a copy: the coding spec is made from
        `spec`, and the stores of `deps` keep the notices and the routing.
        `copies` are the ports of the turn's config in a copy, or None when
        its config gives none, which a coding turn never has.
        """
        view = view_of(events)
        if isinstance(view, Failure):
            return view
        asked = _Asked(session_id, events, view, rows, spec, deps, copies)
        is_asked = asked_workspace(events, rows) is not None
        # A session closed before its first run kept no record of its ask
        # but the notice, so one that never ran is looked up too.
        never_ran = not any(event.type == RUN_STARTED for event in events)
        if (is_asked or never_ran) and view.run_id is None:
            closed = await is_closed(session_id, events, deps)
            if isinstance(closed, Failure):
                return closed
            if closed:
                return await self._used_up(asked)
        if not is_asked or _starts_nothing(view, rows):
            return None
        if view.run_id is not None:
            ended = await self._end_with_no_copy(asked)
            if ended is not None:
                return ended
        return await self._in_copy(asked)

    async def end_processes(self, turn: CodingTurn) -> None:
        """End what the turn's commands left behind its copy's wall.

        A command can start a process that quits its process group, which
        the kill at the command's end does not reach. Between turns no
        command of the copy runs, so whatever still runs behind its wall
        was left there. When some may still run, the turn's outcome stands
        and the failure is logged: the next turn's end tries again, and so
        does the next start of the service.
        """
        if isinstance(self._parts, NoCoding):
            raise ValueError("a turn in a copy has a workspace")
        ended = await self._parts.workspace.end_processes(turn.workspace_id)
        if ended is not None:
            _log.warning(
                "Processes left in workspace %s: %s", turn.workspace_id, ended.message
            )

    def after_turn(self, session_id: str, turned: TurnEnd | Paused | None) -> None:
        """Free the copy of a run that ended, and what waited on it.

        A run holds its copy from the start of its turn in it. One that
        waits for your answer, or holds a call while you keep all work on
        this Mac, is still open and keeps holding it. One that
        ended holds nothing, nor does a turn that found nothing to run, as
        when a job's wake test found nothing new, and each session that
        waited for it is no longer held back: its pending row makes it
        ready at the next pick.
        """
        if not isinstance(turned, PAUSED):
            self._holders = {
                held: holder
                for held, holder in self._holders.items()
                if holder != session_id
            }
        holding = set(self._holders.values())
        self._waiting_for = {
            waiting: holder
            for waiting, holder in self._waiting_for.items()
            if holder in holding
        }

    async def _end_with_no_copy(self, asked: _Asked) -> TurnEnd | Failure | None:
        # An open run's end that needs no copy, or None when it needs one.
        if asked.view.ending is not None:
            return await close_ended(
                asked.session_id, asked.view, asked.rows, asked.spec, asked.deps
            )
        retrying = self._failures.get(asked.session_id)
        if retrying is None or not retrying.stoppable or not _stop_in(asked.rows):
            return None
        self._failures.pop(asked.session_id)
        return await self._end(asked, STOPPED)

    async def _turn_of_copy(
        self, asked: _Asked, parts: CodingParts, copy: WorkspaceHandle, now: str
    ) -> CodingTurn | HeldBack | TurnEnd | Failure:
        # The turn in a copy that is ready, once its kept mark is as it must be.
        marked = await _marked_for(asked, parts.workspace, copy, now)
        if isinstance(marked, Failure):
            return await self._failed(asked, marked)
        if marked.kept_here and not asked.spec.kept_here:
            return await self._refuse(asked, COPY_KEPT_HERE)
        # The copy was made from this ask, which its first run keeps.
        ask = asked_workspace(asked.events, asked.rows)
        spec = replace(asked.spec, asked=ask)
        turn = _turn_in(parts, marked, spec, asked.copies)
        if isinstance(turn, Failure):
            return await self._failed(asked, turn)
        self._failures.pop(asked.session_id, None)
        if _has_a_run(asked.view, asked.rows):
            # The run holds the copy from its turn's start, so the list
            # of workspaces names the session at work.
            self._holders[copy.workspace_id] = asked.session_id
        return turn

    async def _in_copy(
        self, asked: _Asked
    ) -> CodingTurn | HeldBack | TurnEnd | Failure:
        # The turn in the session's copy, or what stands in for it.
        parts = self._parts
        if isinstance(parts, NoCoding):
            return await self._refuse(asked, parts.reason)
        ran = any(event.type == RUN_STARTED for event in asked.events)
        if not ran and review_stopped(asked.rows):
            # The review never starts: its session is closed, and its copy,
            # if made, stays for `code discard`. Once its first run started,
            # as when a kill came before its rows were marked, a stop is
            # that run's to take.
            return await self._refuse(asked, REVIEW_STOPPED)
        now = utc_text(asked.deps.clock.now())
        copy = await session_copy(
            asked.session_id,
            asked.events,
            asked.rows,
            self._holders,
            parts.workspace,
            now,
        )
        if isinstance(copy, WorkspaceHandle):
            return await self._turn_of_copy(asked, parts, copy, now)
        if isinstance(copy, Busy):
            self._waiting_for[asked.session_id] = copy.holder
            return self._dropped(asked.session_id)
        if isinstance(copy, PrepareReview):
            return await self._prepare(asked, parts, copy, now)
        if copy is None:
            raise ValueError("a session that asks for a copy is given one or refused")
        return await self._failed(asked, copy)

    async def _prepare(
        self, asked: _Asked, parts: CodingParts, prepare: PrepareReview, now: str
    ) -> HeldBack | TurnEnd | Failure:
        # A review's start, before its first run. Once its row is put the
        # session is left ready, so the next pick reads that row and starts
        # the run in the copy.
        prepared = await prepare_review(
            prepare, parts.workspace, parts.review, parts.rules, asked.deps.inbox, now
        )
        if prepared is None:
            # A start that worked ends the failures in a row, as a create does.
            self._failures.pop(asked.session_id, None)
            return HeldBack()
        held = await self._failed(asked, prepared)
        retrying = self._failures.get(asked.session_id)
        if retrying is not None:
            # No run has started, so a stop after your row waits for
            # nothing: it ends the review.
            self._failures[asked.session_id] = replace(retrying, review_start=True)
        return held

    async def _failed(
        self, asked: _Asked, failure: Failure
    ) -> HeldBack | TurnEnd | Failure:
        retrying = self._failures.get(asked.session_id)
        count = 1 if retrying is None else retrying.count + 1
        if failure.kind in _FINAL_KINDS or count > len(RETRY_AFTER):
            return await self._refuse(asked, failure.message)
        # A stop ends the run at once, as the loop would, only when a call
        # is open and none started: with none open, a whole reply or a
        # context step comes before the stop, and they need the copy.
        calls = asked.view.open_calls
        stoppable = bool(calls) and not any(call.intents for call in calls)
        self._failures[asked.session_id] = _Retrying(count, stoppable)
        until = asked.deps.clock.now() + RETRY_AFTER[count - 1]
        self._ready.park(asked.session_id, utc_text(until))
        return HeldBack()

    async def _refuse(
        self, asked: _Asked, message: str
    ) -> HeldBack | TurnEnd | Failure:
        self._failures.pop(asked.session_id, None)
        if asked.view.run_id is None:
            refused = await refuse_rows(
                asked.session_id, asked.events, asked.rows, message, asked.deps
            )
            return refused or self._dropped(asked.session_id)
        return await self._end(asked, refusal_end(message))

    async def _end(self, asked: _Asked, move: EndRun) -> TurnEnd | Failure:
        # The run's copy is saved as it ends, through the workspace when
        # coding is on, and the footer checks a tests result against the
        # rules of the copy's repository.
        deps, rules = asked.deps, None
        if not isinstance(self._parts, NoCoding):
            deps = replace(deps, workspace=self._parts.workspace)
            ask = asked_workspace(asked.events, asked.rows)
            # A run starts only once its copy's request is known.
            if ask is not None and ask.request is not None:
                rules = self._parts.rules.get(ask.request.repo)
        return await end_without_copy(
            asked.session_id, asked.events, asked.rows, move, asked.spec, rules, deps
        )

    async def _used_up(self, asked: _Asked) -> HeldBack | Failure:
        used = await turn_away_rows(
            asked.session_id, asked.events, asked.rows, asked.deps
        )
        return used or self._dropped(asked.session_id)

    def _dropped(self, session_id: str) -> HeldBack:
        self._ready.drop(session_id)
        return HeldBack()


async def _marked_for(
    asked: _Asked, workspace: Workspace, copy: WorkspaceHandle, now: str
) -> WorkspaceHandle | Failure:
    # The copy with its kept mark as this turn needs it, before the turn can
    # read or write the copy. A yes that sent the chat out is for its copy too, up
    # to what a run kept here did in it later.
    if asked.spec.kept_here:
        failed = await workspace.mark_kept_here(copy.workspace_id, now)
        return failed or replace(copy, kept_here=True)
    if not copy.kept_here:
        return copy
    said_at = await sent_out_at(asked.session_id, asked.deps.log)
    if said_at is None or isinstance(said_at, Failure):
        return said_at or copy
    return await workspace.send_out(copy.workspace_id, said_at)


def _turn_in(
    parts: CodingParts,
    handle: WorkspaceHandle,
    spec: RunSpec,
    copies: CopyParts | None,
) -> CodingTurn | Failure:
    if copies is None:
        raise ValueError("a coding turn's config gives the ports of a copy")
    ports = copies.kept_here(handle) if spec.kept_here else copies.shown(handle)
    if isinstance(ports, Failure):
        return ports
    coding = _spec_in(parts, handle, spec, ports.wall)
    if isinstance(coding, Failure):
        return coding
    # The run saves and marks its copy through the workspace that made it.
    deps = replace(ports.deps, workspace=parts.workspace)
    return CodingTurn(handle.workspace_id, coding, deps)


def _spec_in(
    parts: CodingParts, handle: WorkspaceHandle, spec: RunSpec, wall: JsonObject
) -> RunSpec | Failure:
    # The run's spec in the copy, by the copy's mode.
    rules = parts.rules[handle.repo]
    if handle.mode == "code":
        if _is_a_jobs_run(spec):
            return job_coding_spec(spec, handle, rules, wall)
        return coding_spec(spec, handle, rules, wall)
    if spec.asked is None or spec.asked.review is None:
        raise ValueError("a review's run keeps the ask its copy was made from")
    # Its start found the name, but the settings may have changed since.
    github = parts.review.github.get(handle.repo)
    if github is None:
        return Failure(
            kind="invalid_input",
            effect="none",
            message=NO_GITHUB.format(repo=handle.repo),
            source="settings",
        )
    review = ReviewOf(spec.asked.review, github, review_rules(rules))
    return review_spec(spec, handle, review, wall)


def _is_a_jobs_run(spec: RunSpec) -> bool:
    # A job's copy is asked for by its brief, which names the job. A run
    # your message starts in that copy is a chat's.
    asked = spec.asked
    return (
        not spec.leaves_job_briefs
        and asked is not None
        and asked.request is not None
        and asked.request.job is not None
    )


def _has_a_run(view: RunView, rows: Sequence[InboxEntry]) -> bool:
    # A run is open, or a message starts one. A turn that only finishes a
    # pending undo works in the copy with no run, so it holds nothing.
    return view.run_id is not None or any(row.inbound.kind == "message" for row in rows)


def _starts_nothing(view: RunView, rows: Sequence[InboxEntry]) -> bool:
    # With no run open, rows that are only stops and presses start no run,
    # and the turn that uses them up, or finds nothing to do, needs no
    # copy. An undo still pending works in the copy.
    no_run = view.run_id is None and view.pending_undo is None
    return no_run and all(row.inbound.kind != "message" for row in rows)


def _stop_in(rows: Sequence[InboxEntry]) -> bool:
    return any(ends_the_open_run(row.inbound) for row in rows)
