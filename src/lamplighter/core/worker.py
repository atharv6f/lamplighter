"""A worker of the service: one ready session of its lane at a time, chats first."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import timedelta
from zoneinfo import ZoneInfo

from lamplighter.core.approval_step import Waiting
from lamplighter.core.chat_session import Wake
from lamplighter.core.coding_start import (
    CodingParts,
    CodingStarts,
    CodingTurn,
    HeldBack,
    NoCoding,
)
from lamplighter.core.from_step import is_from_step_key
from lamplighter.core.from_step_turn import NotStarted, from_step_parts
from lamplighter.core.hold_step import Holding
from lamplighter.core.job_kept import row_kept_here
from lamplighter.core.job_runs import (
    NO_CONFIG_REASON,
    NO_CONFIG_WHY,
    job_of,
    refusal_notice,
    repair_refusal_notice,
)
from lamplighter.core.job_sessions import JobSessions
from lamplighter.core.model_wait import AwaitingModel
from lamplighter.core.next_move import ends_the_open_run
from lamplighter.core.not_run import tell_not_run
from lamplighter.core.not_taken import late_notice
from lamplighter.core.occurrence_facts import is_rehearsal_key
from lamplighter.core.open_questions import OpenQuestions
from lamplighter.core.progress_text import finished_line, open_run_id, working_line
from lamplighter.core.put_aside import follow_up_spec
from lamplighter.core.recovery import unfinished_work
from lamplighter.core.rehearsals import rehearsed_key
from lamplighter.core.reply_places import ReplyPlaces
from lamplighter.core.right_of_way import (
    GaveWay,
    GivesWay,
    GoesFirst,
    RightOfWay,
    Until,
    Way,
    is_paused,
)
from lamplighter.core.routing import use_up_unstarted
from lamplighter.core.run_configs import (
    TurnParts,
    is_no_config,
    kept_if_it_starts_here,
)
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_ending import TurnEnd
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_turn import run_turn
from lamplighter.core.run_view import view_of
from lamplighter.core.sender import Sender
from lamplighter.core.session_answering import answering_as, how_run_answers
from lamplighter.core.session_lanes import CHAT_LANE, HANDED_LANE, Lane, SessionLanes
from lamplighter.core.session_model import model_of_turn
from lamplighter.core.session_privacy import (
    kept_now,
    open_run_is_kept,
    sent_out_at,
)
from lamplighter.core.session_roots import SessionRoots
from lamplighter.core.sign_in_wait import AwaitingSignIn
from lamplighter.core.turned import Paused, Turned
from lamplighter.core.whose_run import is_follow_up, is_your_run
from lamplighter.core.worker_queue import (
    GAVE_WAY,
    SHADOW,
    UNDO,
    Place,
    ReadySessions,
    place_of,
)
from lamplighter.ports import (
    JOBS_CHANNEL,
    SHADOW_CHANNEL,
    Channel,
    Event,
    Failure,
    Inbound,
    InboxEntry,
    OccurrenceRow,
    job_session_id,
    utc_text,
)

# The longest the worker waits for a wake before it looks again, so a
# parked session whose question has closed is taken up within this.
LOOK_S = 15.0
# When the first progress line of a run is shown, and how often after.
FIRST_PROGRESS_S = 10.0
PROGRESS_EVERY_S = 15.0
# How often a run that waits for your sign-in looks for one, since a sign-in
# made in the terminal tells the service nothing. Each look starts the
# Keychain's program once, so it is not made at every pick.
SIGN_IN_LOOK = timedelta(seconds=60)
_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class WorkerParts:
    """What the worker runs sessions with.

    `deps` holds the stores, the clock and the configs out of use, which
    the worker reads between turns. `run_parts(events, job, kept_here)` gives
    the spec and the parts of a session's turn, from its log, the
    occurrence whose job's run it is or None, and whether it is kept here.
    `handed_parts(events, kept_here)` gives those of a call the app hands over.
    `rehearsal_parts(events, row)` gives those of a shadow session's turn,
    which rehearses the occurrence of `row`, or None when it is not to
    start. `rehearsal_row(key)` gives the row of a rehearsal you asked
    for, which the ledger does not hold, or None once its job is gone.
    A job's session has `settled(row)` called after each of its turns.
    `pick` gives the channel to show a session's progress through, as the
    sender's does. `zone` gives the one your times are shown in now. `coding` is
    what a coding session's runs are built with, or why no copy can be
    made. `lane` is the lane whose sessions this worker carries on, as
    `lanes`, which every worker shares, tells each session's. `way`, which
    they share too, lets the chat lane's runs go first on this Mac's models.
    """

    deps: Deps
    run_parts: Callable[
        [Sequence[Event], OccurrenceRow | None, bool], Awaitable[TurnParts | Failure]
    ]
    handed_parts: Callable[[Sequence[Event], bool], Awaitable[TurnParts | Failure]]
    rehearsal_parts: Callable[
        [Sequence[Event], OccurrenceRow], Awaitable[TurnParts | None | Failure]
    ]
    rehearsal_row: Callable[[str], Awaitable[OccurrenceRow | None | Failure]]
    jobs: JobSessions
    settled: Callable[[OccurrenceRow], Awaitable[Failure | None]]
    ready: ReadySessions
    questions: OpenQuestions
    channels: ReplyPlaces
    sender: Sender
    pick: Callable[[str, str], Channel | None]
    zone: Callable[[], ZoneInfo]
    coding: CodingParts | NoCoding
    lane: Lane
    lanes: SessionLanes
    way: RightOfWay


@dataclass(frozen=True)
class _GaveWay:
    # A session whose run stopped half way: until when, the channel its
    # messages go to, and the newest message its last turn found.
    until: Until
    channel: str | None
    seen: int


class Worker:
    """Picks the next ready session and carries it on, until a store fails.

    Callers can rely on this:

    - It carries on only the sessions of its lane, as `lanes` tells them
      at each pick, and a child's work in its root's lane. A session
      another lane is carrying on is never picked. One session is carried on
      at a time, and the next is picked by the queue's rules each time,
      from the inbox as it is then.
    - A session with a message waiting is ready, even a parked one, but
      for a coding session held back as below.
    - A run that waits for your answer parks its session until the
      question closes or a message comes, and its question is put in the
      map of open questions. A question this process has not shown is
      shown again, once, marked as a repeat.
    - A run that waits for you to sign in again is looked at every
      `SIGN_IN_LOOK`, and at once after `look_at_sign_ins`.
    - A chat's run stops half way, between two steps, once you answer another
      chat's question. That chat goes on first, then the run that stopped.
    - A run that gave way to a chat stays ready. It is passed over while the
      chat's turn goes on, but for a stop, and then goes on before the rest.
      Meanwhile the worker carries other sessions on.
    - While you have all work paused, a worker of any lane but the chats'
      carries on only a session with a stop or an undo a kill cut off. The
      runs it stopped half way go on first once you resume.
    - A parked session whose run's config is taken out of use is ready at
      the next pick, so its run ends then and not when its question closes.
    - A session whose undo a kill cut off is carried on before any other,
      so its undo is finished first, and `undos_finished` waits for them all.
    - A coding session's turn runs in its copy. One whose copy cannot be
      had now is held back, and one whose copy cannot be had at all is
      closed, as `CodingStarts` says.
    - A sub-run's child is never carried on by itself: its rows and its
      open run make its root ready, whose pass carries it. A root that
      waits on its child's question is woken only by a row for that child,
      a stop or a message you changed, so any other message to it waits for
      the child without the root being carried on again and again. A
      child's row that is left when its root's turn is over answers nothing,
      and is used up.
    - A run your message starts in a job's session is a chat's, with a
      chat's accounts and limits, and it is kept here when the job is. One
      you send while the job works joins the job's run. The job's own brief
      and its repairs always run on the job's.
    - A shadow session is carried on after every other, and never before
      its job's session has started. It shows no progress
      and settles nothing, and your /stop on its job's channel reaches it.
      One whose rollout left the shadow stage before it started has its
      brief used up, with no run. A rehearsal you asked for has no job's
      session: it waits for none, and its brief is used up, with no run,
      once its job is gone.
    - `between_turns` runs its work while no session of its lane is carried on, and
      `if_idle` does so only when none is right now.
    - The sender is woken after every turn.
    - A `needs_user` from choosing the config of a chat with no run open,
      as with no config in use, is told under each of its messages, whose
      rows are used up with no run. A job's session with no config in use
      and no run open is told the same, each brief of the job by the job's
      own notice, and its occurrence settles as refused with `no_config`.
      Any other `Failure` from a store, or from choosing a turn's config,
      ends `run` and is returned.
    """

    def __init__(self, parts: WorkerParts) -> None:
        """Start with its wake flag down."""
        self._parts = parts
        self._working_channel: str | None = None
        # The run whose progress was shown, by session, while it waits for
        # an answer: its end is shown by the turn that ends it.
        self._shown_runs: dict[str, str] = {}
        # The due time of each job's session seen, which places it in the
        # queue after every other session.
        self._due: dict[str, str] = {}
        # The sessions found at the start with an undo not finished.
        self._undoing: set[str] = set()
        self._no_undo_left = asyncio.Event()
        self._no_undo_left.set()
        # The child whose question, held call or model each parked root waits on.
        self._child_asking: dict[str, str] = {}
        # The parked sessions that hold a call while you keep all work on
        # this Mac, woken when you switch it off.
        self._parked_held: set[str] = set()
        # The sessions whose open run a model elsewhere may read. A message
        # kept on this Mac waits for the run after it, so it wakes none of them.
        self._open_elsewhere: set[str] = set()
        # The parked sessions whose run waits for a model being downloaded,
        # woken once it is here or its download failed.
        self._parked_awaiting: dict[str, AwaitingModel] = {}
        # The accounts each parked session's run waits for you to sign in to.
        self._parked_sign_ins: dict[str, tuple[tuple[str, str], ...]] = {}
        # The sessions whose run stopped half way, as each stopped.
        self._gave_way: dict[str, _GaveWay] = {}
        # The runs a kill left open that have had no turn since.
        self._left_open: set[str] = set()
        # The newest message there was when the turn going on was picked.
        self._newest_picked = 0
        # The newest answer of yours that a run of this lane stepped aside for.
        self._stepped_aside_for = 0
        self._way: Way = self._way_of(parts)
        self._roots = SessionRoots(parts.deps.log)
        # The occurrence each shadow session seen rehearses, by session.
        self._rehearsing: dict[str, str] = {}
        # The stored config of each parked session's run, by session.
        self._parked_configs: dict[str, str] = {}
        # The jobs' sessions where a run of yours is parked. What the job itself
        # puts there waits for that run's end, so it doesn't wake it.
        self._your_runs: set[str] = set()
        # Held for each turn, and by work that must not run during one.
        self._turn = asyncio.Lock()
        self._coding = CodingStarts(parts.coding, parts.ready)
        self.wake = Wake()

    def _way_of(self, parts: WorkerParts) -> Way:
        if parts.lane == CHAT_LANE:
            return GoesFirst(parts.way, self._another_was_answered)
        # A call the app handed over asks no model, so it is in no chat's way, and
        # your pause is for work you aren't waiting for.
        return None if parts.lane == HANDED_LANE else GivesWay(parts.way)

    def working_session(self, channel: str) -> str | None:
        """Give the session being carried on, when its messages are of `channel`."""
        working = self._parts.ready.working
        return working if self._working_channel == channel else None

    def gave_way(self, channel: str) -> tuple[str, ...]:
        """Give the sessions of `channel` whose run stopped half way and waits."""
        working = self._parts.ready.working
        return tuple(
            session_id
            for session_id, stopped in self._gave_way.items()
            if stopped.channel == channel and session_id != working
        )

    def holders(self) -> dict[str, str]:
        """Give each copy an open run of this lane holds, with that run's session."""
        return self._coding.holders()

    def look_at_sign_ins(self) -> None:
        """Make ready each run that waits for a sign-in, as you may have made one."""
        now = utc_text(self._parts.deps.clock.now())
        for session_id in sorted(self._parked_sign_ins):
            self._parts.ready.mark_ready(session_id, now)
        self._parked_sign_ins.clear()
        self.wake.wake()

    def awaited_accounts(self) -> frozenset[tuple[str, str]]:
        """Give each account a parked run waits for, and when it was refused."""
        waits = self._parked_sign_ins.values()
        return frozenset(account for accounts in waits for account in accounts)

    async def mark_unfinished(self) -> Failure | None:
        """Make ready each session with a run or undo open, or an effect unsettled."""
        work = await unfinished_work(self._parts.deps.log, self._parts.deps.ledger)
        if isinstance(work, Failure):
            return work
        now = utc_text(self._parts.deps.clock.now())
        for open_ in work.sessions:
            failed = await self._mark_open(open_.session.session_id, now)
            if failed is not None:
                return failed
        for effect in work.other_effects:
            root = await self._roots.root_of(effect.action.session_id)
            if isinstance(root, Failure):
                return root
            mine = await self._is_mine(root, ())
            if isinstance(mine, Failure):
                return mine
            if mine:
                self._parts.ready.mark_ready(root, now)
        return None

    async def _mark_open(self, session_id: str, now: str) -> Failure | None:
        # Makes ready a session with a run or an undo open, or its root.
        root = await self._roots.root_of(session_id)
        if isinstance(root, Failure):
            return root
        mine = await self._is_mine(root, ())
        if isinstance(mine, Failure):
            return mine
        if not mine:
            return None
        if root != session_id:
            # A child's open run is carried by its root's pass, and the
            # root has its own run open, which places it.
            self._parts.ready.mark_ready(root, now)
            return None
        noted = await self._note_open_root(session_id)
        if noted is None:
            self._parts.ready.mark_ready(session_id, now)
        return noted

    async def _note_open_root(self, session_id: str) -> Failure | None:
        # What a root with a run or an undo open needs known after a restart.
        # A job's brief is no longer pending, so its due time is read from
        # its row, which places it after every other session.
        job = await self._parts.jobs.row_of(session_id)
        if isinstance(job, Failure):
            return job
        if job is not None:
            self._due[session_id] = job.due_at
        events = await self._parts.deps.log.read(session_id, 0)
        if isinstance(events, Failure):
            return events
        # A shadow session's first message names the occurrence it
        # rehearses, so it is known again after a restart.
        key = rehearsed_key(events)
        if key is not None:
            self._rehearsing[session_id] = key
        undoing = _undo_pending(events)
        if isinstance(undoing, Failure):
            return undoing
        if undoing:
            self._undoing.add(session_id)
            self._no_undo_left.clear()
        self._coding.note_open(session_id, events)
        self._left_open.add(session_id)
        return None

    async def undos_finished(self) -> None:
        """Wait until each undo of this lane that a kill cut off has had its turn."""
        await self._no_undo_left.wait()

    def _undo_had_its_turn(self, session_id: str) -> None:
        self._undoing.discard(session_id)
        if not self._undoing:
            self._no_undo_left.set()

    async def between_turns[T](self, work: Callable[[], Awaitable[T]]) -> T:
        """Do `work` once the turn going on, if any, ends, with no turn begun in it."""
        async with self._turn:
            return await work()

    async def if_idle[T](self, work: Callable[[], Awaitable[T]]) -> T | None:
        """Do `work` with no turn begun in it, or nothing and None while one goes on."""
        # Nothing waits between the look and the taking, so no turn slips in.
        return None if self._turn.locked() else await self.between_turns(work)

    async def run(self) -> Failure:
        """Carry its lane's sessions on, one at a time, until a store fails."""
        clock = self._parts.deps.clock
        while True:
            self.wake.clear()
            picked = await self._pick()
            if isinstance(picked, Failure):
                return picked
            if picked is None:
                if not self.wake.raised:
                    await self.wake.wait_at_most(LOOK_S, clock)
                continue
            session_id, entries = picked
            self._left_open.discard(session_id)
            self._newest_picked = max((row.inbox_id for row in entries), default=0)
            try:
                async with self._turn:
                    failed = await self._carry_on(session_id, entries)
            finally:
                self._parts.lanes.release(session_id)
            if failed is not None:
                return failed

    async def _pick(self) -> tuple[str, Sequence[InboxEntry]] | None | Failure:
        ready = self._parts.ready
        now = utc_text(self._parts.deps.clock.now())
        ready.wake_parked(now)
        failed = await self._wake_out_of_use(now)
        if failed is not None:
            return failed
        self._wake_held(now)
        self._wake_awaiting(now)
        pending = await self._parts.deps.inbox.pending()
        if isinstance(pending, Failure):
            return pending
        rows = await self._lane_rows(pending)
        if isinstance(rows, Failure):
            return rows
        for session_id, waiting in rows.items():
            # A pending row is work for its session, even a parked one, but
            # for one that waits on its child, and for a coding session that
            # cannot have its copy yet.
            wakes = any(self._wakes(session_id, row) for row in waiting)
            if wakes and not self._coding.holds_back(
                session_id, _own(session_id, waiting)
            ):
                ready.mark_ready(session_id, now)
        held = await self._hold_early_rehearsals(rows)
        if held is not None:
            return held
        return await self._next_of_lane(rows)

    async def _lane_rows(
        self, pending: Sequence[InboxEntry]
    ) -> dict[str, list[InboxEntry]] | Failure:
        # The pending rows of this lane's roots, by root, oldest first. A
        # child's row is its root's.
        by_root: dict[str, list[InboxEntry]] = {}
        for entry in pending:
            root = await self._roots.root_of_row(entry.inbound)
            if isinstance(root, Failure):
                return root
            by_root.setdefault(root, []).append(entry)
        rows: dict[str, list[InboxEntry]] = {}
        for root, entries in by_root.items():
            mine = await self._is_mine(root, _own(root, entries))
            if isinstance(mine, Failure):
                return mine
            if not mine:
                continue
            rows[root] = entries
            for entry in entries:
                if entry.inbound.channel == JOBS_CHANNEL:
                    # A brief is sent at its occurrence's due time.
                    self._due[root] = entry.inbound.sent_at
                elif entry.inbound.channel == SHADOW_CHANNEL:
                    self._rehearsing[root] = entry.inbound.native_id
        return rows

    async def _next_of_lane(
        self, rows: Mapping[str, Sequence[InboxEntry]]
    ) -> tuple[str, Sequence[InboxEntry]] | None | Failure:
        # The ready session to carry on next, claimed for this lane, with its
        # rows. One made ready here and told since as another lane's, as a
        # job's session is once your message starts its next run, is
        # dropped: its rows make it ready in its own lane. One another lane
        # is carrying on is passed over and stays ready; it is picked within
        # a look once that turn is over.
        lanes = self._parts.lanes
        while True:
            found = self._parts.ready.next_session(
                lambda session_id, ready_at: self._place(
                    session_id,
                    [row.inbound for row in rows.get(session_id, ())],
                    ready_at,
                ),
                lambda session_id: (
                    lanes.is_carried(session_id)
                    or self._must_wait(session_id, rows.get(session_id, ()))
                ),
            )
            if found is None:
                return None
            # Claimed before the reads below, so no other lane can take it
            # meanwhile. Its rows are read again: the lane that carried it on
            # until now may have used some of them up since the pick began.
            lanes.claim(found)
            try:
                entries = await self._rows_if_mine(found)
            except BaseException:
                # Cancelled as the service stops, or a bug: no turn follows
                # that would let the session go.
                lanes.release(found)
                raise
            if isinstance(entries, list):
                return found, entries
            lanes.release(found)
            if entries is not None:
                return entries
            self._parts.ready.drop(found)

    def _must_wait(self, session_id: str, rows: Sequence[InboxEntry]) -> bool:
        # An undo a kill cut off waits for nothing, as you said yes to it. Nor
        # does a stop, since it ends the run with no step more. One the run's
        # last turn left, as it was not the stop's turn yet, waits with it.
        if session_id in self._undoing:
            return False
        stopped = self._gave_way.get(session_id)
        seen = 0 if stopped is None else stopped.seen
        if any(ends_the_open_run(r.inbound) and r.inbox_id > seen for r in rows):
            return False
        if is_paused(self._way):
            # A question is answered, or closed at its end, while you have
            # work paused: your yes would come too late once you resume. A
            # run a kill left open gets one turn, which finds its question.
            asking = self._parts.questions.of(session_id) is not None
            return not asking and session_id not in self._left_open
        if stopped is None or stopped.until == "you_resume":
            return False
        return self._parts.way.is_taken()

    async def _rows_if_mine(self, root: str) -> list[InboxEntry] | None | Failure:
        # The pending rows of a root and its children now, oldest first, or
        # None when the root is another lane's.
        pending = await self._parts.deps.inbox.pending()
        if isinstance(pending, Failure):
            return pending
        rows: list[InboxEntry] = []
        for entry in pending:
            found = await self._roots.root_of_row(entry.inbound)
            if isinstance(found, Failure):
                return found
            if found == root:
                rows.append(entry)
        mine = await self._is_mine(root, _own(root, rows))
        if isinstance(mine, Failure):
            return mine
        return rows if mine else None

    async def _another_was_answered(self) -> bool | Failure:
        # Whether an answer of yours waits for a chat other than the one being
        # carried on. Each answer is stepped aside for once, so one that no turn
        # takes, as when another lane has its session, holds this run up no more.
        pending = await self._parts.deps.inbox.pending()
        if isinstance(pending, Failure):
            return pending
        for row in pending:
            is_new = row.inbox_id > self._stepped_aside_for
            if row.inbound.kind != "approval_answer" or not is_new:
                continue
            root = await self._roots.root_of_row(row.inbound)
            if isinstance(root, Failure):
                return root
            mine = await self._is_mine(root, [row])
            if isinstance(mine, Failure):
                return mine
            if mine and root != self._parts.ready.working:
                self._stepped_aside_for = row.inbox_id
                return True
        return False

    async def _is_mine(self, root: str, rows: Sequence[InboxEntry]) -> bool | Failure:
        lane = await self._parts.lanes.lane(root, rows)
        return lane if isinstance(lane, Failure) else lane == self._parts.lane

    def _wakes(self, root: str, row: InboxEntry) -> bool:
        inbound = row.inbound
        if inbound.kept_here and not row.taken_back and root in self._open_elsewhere:
            # A message you changed ends that run, which never reads its words.
            return ends_the_open_run(inbound)
        child = self._child_asking.get(root)
        if inbound.channel == JOBS_CHANNEL and root in self._your_runs:
            return False
        mine = child is None or inbound.conversation == child
        return mine or ends_the_open_run(inbound)

    async def _hold_early_rehearsals(
        self, rows: Mapping[str, Sequence[InboxEntry]]
    ) -> Failure | None:
        # The tick puts a rehearsal's brief just before its job's, and a
        # kill can come between the two. A rehearsal waits until its job's
        # session has started, so it never runs ahead of the job it
        # rehearses. Its pending row makes it ready again at the next pick.
        for session_id in rows:
            key = self._rehearsing.get(session_id)
            if key is None or is_rehearsal_key(key) or is_from_step_key(key):
                continue
            events = await self._parts.deps.log.read(job_session_id(key), 0)
            if isinstance(events, Failure):
                return events
            if not events:
                self._parts.ready.drop(session_id)
        return None

    async def _wake_out_of_use(self, now: str) -> Failure | None:
        # A revert or a withdrawal is written by a command in another
        # process, so the rows are read at each pick while a parked run has
        # a stored config.
        if not self._parked_configs:
            return None
        out_of_use = await self._parts.deps.out_of_use()
        if isinstance(out_of_use, Failure):
            return out_of_use
        for session_id, config_id in sorted(self._parked_configs.items()):
            if config_id in out_of_use:
                self._parts.ready.mark_ready(session_id, now)
        return None

    def _wake_held(self, now: str) -> None:
        # The hold is switched off by an act of the owner link, which may be
        # in another process, so it is read at each pick while a run holds.
        if not self._parked_held or self._parts.deps.keep_here():
            return
        for session_id in sorted(self._parked_held):
            self._parts.ready.mark_ready(session_id, now)
        self._parked_held.clear()

    def _wake_awaiting(self, now: str) -> None:
        coming = self._parts.deps.coming()
        for session_id, wait in sorted(self._parked_awaiting.items()):
            if wait.is_over(coming):
                self._parts.ready.mark_ready(session_id, now)
                del self._parked_awaiting[session_id]

    def _place(self, session_id: str, rows: Sequence[Inbound], ready_at: str) -> Place:
        if session_id in self._undoing:
            return Place(UNDO, ready_at)
        if session_id in self._gave_way:
            return Place(GAVE_WAY, ready_at)
        if session_id in self._rehearsing:
            return Place(SHADOW, ready_at)
        return place_of(rows, self._due.get(session_id), ready_at)

    async def _carry_on(
        self, session_id: str, entries: Sequence[InboxEntry]
    ) -> Failure | None:
        parts = self._parts
        events = await parts.deps.log.read(session_id, 0)
        if isinstance(events, Failure):
            return events
        # Kept once seen, so a later row of a shadow session, such as a
        # stop while its run is open, is never taken as a chat's.
        key = self._rehearsing.get(session_id) or rehearsed_key(events)
        if key is not None:
            self._rehearsing[session_id] = key
            return await self._rehearse(session_id, events, key)
        job = await parts.jobs.row_of(session_id)
        if isinstance(job, Failure):
            return job
        # A message you took back is used up by the turn before anything
        # else, so it never makes the session kept, asks for a copy, or
        # names the channel the turn is shown on.
        waiting = entries
        entries = [entry for entry in entries if not entry.taken_back]
        rows = [entry.inbound for entry in entries]
        own = _own(session_id, entries)
        turn = await self._turn_parts(session_id, events, job, own, rows)
        if isinstance(turn, Failure):
            return await self._not_started(session_id, events, waiting, job, turn)
        coding = await self._coding.turn_of(
            session_id,
            events,
            own,
            turn.spec,
            turn.deps,
            turn.copies,
        )
        if isinstance(coding, Failure):
            return coding
        if isinstance(coding, HeldBack):
            # A notice that the session cannot have its copy may be due.
            parts.sender.wake.wake()
            failed = None
        elif isinstance(coding, TurnEnd):
            # Its open run was ended with no turn in its copy.
            self._coding.after_turn(session_id, coding)
            self._due.pop(session_id, None)
            failed = await self._finish_shown(session_id, rows)
            if failed is None:
                failed = await self._after(session_id, coding)
        else:
            failed = await self._take_turn(
                session_id, rows, turn.spec, turn.deps, coding
            )
        if failed is not None or job is None:
            return failed
        return await parts.settled(job)

    async def _turn_parts(
        self,
        session_id: str,
        events: Sequence[Event],
        job: OccurrenceRow | None,
        own: Sequence[InboxEntry],
        rows: Sequence[Inbound],
    ) -> TurnParts | Failure:
        log = self._parts.deps.log
        open_one = open_run_is_kept(events)
        kept_here = (
            await kept_now(session_id, events, log) if open_one is None else open_one
        )
        if isinstance(kept_here, Failure):
            return kept_here
        if open_one is None:
            kept_here = kept_here or any(row.kept_here for row in rows)
        if self._parts.lane == HANDED_LANE:
            # It asks no model, so neither the chat's model nor where a run
            # starts matters to it.
            return await self._parts.handed_parts(events, kept_here)
        yours = job is not None and is_your_run(events, [row.inbound for row in own])
        if isinstance(yours, Failure):
            return yours
        asks = (
            is_follow_up(events, [row.inbound for row in own])
            if job is not None and not yours
            else False
        )
        if isinstance(asks, Failure):
            return asks
        name = await model_of_turn(session_id, events, log)
        if isinstance(name, Failure):
            return name

        how = how_run_answers(events, rows)

        async def parts_when(kept_here: bool) -> TurnParts | Failure:
            if job is None or not yours:
                turn = await self._parts.run_parts(events, job, kept_here)
            else:
                turn = await self._your_run_after(events, job, kept_here)
            if isinstance(turn, Failure):
                return turn
            spec = follow_up_spec(turn.spec) if asks else turn.spec
            return replace(turn, spec=answering_as(spec, name, how))

        return await kept_if_it_starts_here(
            parts_when, kept_here, is_open=open_one is not None
        )

    async def _your_run_after(
        self, events: Sequence[Event], job: OccurrenceRow, kept_here: bool
    ) -> TurnParts | Failure:
        # Your message in a job's session starts a chat's run, with a chat's
        # accounts and limits: the job's are for a run nobody watches. What a
        # job kept here holds stays here, until you send this chat out.
        if job_of(job).kept_here and not kept_here:
            sent = await sent_out_at(job_session_id(job.key), self._parts.deps.log)
            if isinstance(sent, Failure):
                return sent
            kept_here = sent is None
        turn = await self._parts.run_parts(events, None, kept_here)
        if isinstance(turn, Failure):
            return turn
        return replace(turn, spec=replace(turn.spec, leaves_job_briefs=True))

    async def _not_started(
        self,
        session_id: str,
        events: Sequence[Event],
        entries: Sequence[InboxEntry],
        job: OccurrenceRow | None,
        failed: Failure,
    ) -> Failure | None:
        # A run that cannot start until you do something, as with no config
        # in use, is told why under each message, a job's brief by its
        # job's notice, and its rows are used up, and the service goes on.
        # Any other failure, a job's other `needs_user`, and one for a run
        # already open, whose stops must reach it, end `run`.
        if failed.kind != "needs_user" or open_run_id(events) is not None:
            return failed
        # A job is refused for a reason its notice and its row can name.
        if job is not None and not is_no_config(failed):
            return failed
        own = _own(session_id, entries)
        if job is not None:
            refused = await self._refuse_briefs(job, own)
            if refused is not None:
                return refused
        told = await tell_not_run(
            session_id, events, own, failed.message, self._parts.deps
        )
        # An undo that a kill cut off waits here for your next message, and
        # the work that waits for it goes on.
        self._undo_had_its_turn(session_id)
        # Ended as any turn is, so the session is not picked again with
        # nothing left to carry on.
        ended = await self._after(session_id, told)
        if ended is not None or job is None:
            return ended
        return await self._parts.settled(job)

    async def _refuse_briefs(
        self, job: OccurrenceRow, entries: Sequence[InboxEntry]
    ) -> Failure | None:
        # Each brief of the job, its first or a repair's, gets the job's own
        # notice, whose id the occurrence settles as refused by.
        outbox = self._parts.deps.outbox
        for entry in entries:
            inbound = entry.inbound
            if inbound.channel != JOBS_CHANNEL or inbound.follow_up is not None:
                continue
            repair = inbound.repair
            notice = (
                refusal_notice(job, NO_CONFIG_REASON, NO_CONFIG_WHY)
                if repair is None
                else repair_refusal_notice(
                    job, repair.attempt, NO_CONFIG_REASON, NO_CONFIG_WHY
                )
            )
            queued = await outbox.enqueue(notice)
            if queued is not None:
                return queued
        return None

    async def _take_turn(
        self,
        session_id: str,
        rows: Sequence[Inbound],
        spec: RunSpec,
        deps: Deps,
        coding: CodingTurn | None,
    ) -> Failure | None:
        # One turn of the session, in its copy when `coding` names one.
        if coding is not None:
            spec, deps = coding.spec, coding.deps
        name = await self._channel_name(session_id, rows)
        if isinstance(name, Failure):
            return name
        progress = self._progress_channel(session_id, name)
        turned = await self._turn_shown(session_id, spec, deps, name, progress)
        if coding is not None:
            await self._coding.end_processes(coding)
        if not isinstance(turned, Failure):
            # A turn finishes a pending undo before anything else.
            self._undo_had_its_turn(session_id)
            self._coding.after_turn(session_id, turned)
        self._open_elsewhere.discard(session_id)
        ended = isinstance(turned, TurnEnd) or turned is None
        if spec.leaves_job_briefs and not ended:
            self._your_runs.add(session_id)
        else:
            self._your_runs.discard(session_id)
        if ended:
            # Its run is over, or none was left to run, as when a wake test
            # found nothing new: its due time places nothing any more.
            self._due.pop(session_id, None)
        elif not spec.kept_here:
            self._open_elsewhere.add(session_id)
        return await self._after(session_id, turned)

    async def _rehearse(
        self, session_id: str, events: Sequence[Event], key: str
    ) -> Failure | None:
        # A shadow session's turn: its job is the real session's, read from
        # its row, which the tick wrote before it put the rehearsal's brief.
        # A rehearsal you asked for has no real session, and its row is
        # built again from the job as it is now.
        if is_from_step_key(key):
            return await self._rerun(session_id, events, key)
        parts = self._parts
        yours = is_rehearsal_key(key)
        job = await (parts.rehearsal_row(key) if yours else self._real_row(key))
        if isinstance(job, Failure):
            return job
        briefs = await self._briefs_of(session_id)
        if isinstance(briefs, Failure):
            return briefs
        if job is not None:
            # You may have sent the job out since, but its brief went in as kept.
            job = row_kept_here(job, any(brief.kept_here for brief in briefs))
        turn = None if job is None else await parts.rehearsal_parts(events, job)
        if isinstance(turn, Failure):
            return turn
        if turn is None:
            used = await use_up_unstarted(session_id, parts.deps)
            return await self._after(session_id, used)
        # Your /stop on the job's channel reaches the rehearsal as it would
        # the job, but no progress is shown there.
        name = None if yours else await parts.channels.channel_of(job_session_id(key))
        if isinstance(name, Failure):
            return name
        turned = await self._turn_shown(session_id, turn.spec, turn.deps, name, None)
        return await self._after(session_id, turned)

    async def _briefs_of(self, session_id: str) -> tuple[Inbound, ...] | Failure:
        pending = await self._parts.deps.inbox.pending()
        if isinstance(pending, Failure):
            return pending
        return tuple(
            row.inbound for row in pending if row.inbound.conversation == session_id
        )

    async def _rerun(
        self, session_id: str, events: Sequence[Event], key: str
    ) -> Failure | None:
        # A re-run from a step: a rehearsal that carries a stored run on
        # from one of its model calls. Its brief came from the app.
        parts = self._parts
        turn = await from_step_parts(
            session_id, events, key, parts.deps, parts.run_parts
        )
        if isinstance(turn, Failure):
            return turn
        if isinstance(turn, NotStarted):
            used = await use_up_unstarted(session_id, parts.deps)
            return await self._after(session_id, used)
        turned = await self._turn_shown(session_id, turn.spec, turn.deps, None, None)
        return await self._after(session_id, turned)

    async def _real_row(self, key: str) -> OccurrenceRow | Failure:
        job = await self._parts.jobs.row_of(job_session_id(key))
        if job is None:
            raise ValueError(f"a rehearsal of {key} has no job's row")
        return job

    async def _turn_shown(
        self,
        session_id: str,
        spec: RunSpec,
        deps: Deps,
        name: str | None,
        progress: Channel | None,
    ) -> Turned:
        # One turn of the session, its progress shown on `progress` if any.
        parts = self._parts
        parts.ready.begin(session_id)
        self._working_channel = name
        shown = self._shown_runs.pop(session_id, None)
        showing = (
            None if progress is None else _Progress(session_id, progress, parts, shown)
        )
        task = None if showing is None else asyncio.ensure_future(showing.show())
        try:
            turned = await run_turn(session_id, spec, replace(deps, way=self._way))
        finally:
            if isinstance(self._way, GoesFirst):
                parts.way.give_back()
            parts.ready.end()
            self._working_channel = None
            if task is not None:
                task.cancel()
                await asyncio.wait([task])
        if showing is not None:
            await showing.finish()
            if showing.shown is not None:
                self._shown_runs[session_id] = showing.shown
        return turned

    async def _finish_shown(
        self, session_id: str, rows: Sequence[Inbound]
    ) -> Failure | None:
        # A run whose progress was shown, ended with no turn, shows its end
        # as a turn that ends it would.
        shown = self._shown_runs.pop(session_id, None)
        if shown is None:
            return None
        name = await self._channel_name(session_id, rows)
        if isinstance(name, Failure):
            return name
        progress = self._progress_channel(session_id, name)
        if progress is not None:
            await _Progress(session_id, progress, self._parts, shown).finish()
        return None

    async def _channel_name(
        self, session_id: str, rows: Sequence[Inbound]
    ) -> str | None | Failure:
        channels = self._parts.channels
        name = await channels.channel_of(session_id)
        if name is not None or not rows:
            return name
        # A session's first message starts it in this turn.
        return await channels.of_first(session_id, rows[0].channel)

    def _progress_channel(self, session_id: str, name: str | None) -> Channel | None:
        if name is None:
            return None
        through = self._parts.pick(name, session_id)
        if through is None or not through.capabilities.edits:
            return None
        return through

    async def _after(self, session_id: str, turned: Turned) -> Failure | None:
        parts = self._parts
        if isinstance(turned, Failure):
            _log.error("Session %s failed: %s", session_id[:8], turned.kind)
            return turned
        parts.sender.wake.wake()
        self._child_asking.pop(session_id, None)
        self._gave_way.pop(session_id, None)
        self._parked_held.discard(session_id)
        self._parked_awaiting.pop(session_id, None)
        self._parked_sign_ins.pop(session_id, None)
        if isinstance(turned, GaveWay):
            return await self._stopped_half_way(session_id, turned.until)
        used = await self._use_up_children_rows(session_id, _waiting_on(turned))
        if used is not None:
            return used
        if isinstance(turned, Waiting):
            return await self._park(session_id, turned)
        parts.questions.remove(session_id)
        if isinstance(turned, Holding):
            self._parked_held.add(session_id)
            self._park_unasked(session_id, turned, turned.until)
            return None
        if isinstance(turned, AwaitingModel):
            self._parked_awaiting[session_id] = turned
            self._park_unasked(session_id, turned, None)
            return None
        if isinstance(turned, AwaitingSignIn):
            self._parked_sign_ins[session_id] = turned.accounts
            self._park_unasked(session_id, turned, self._next_look(turned.until))
            return None
        self._parked_configs.pop(session_id, None)
        # A message still waiting makes it ready again at the next pick.
        parts.ready.drop(session_id)
        return None

    async def _stopped_half_way(self, root: str, until: Until) -> Failure | None:
        # It stays ready, and is passed over until it may go on. A row of a
        # child stays too, for the turn that carries the child on.
        parts = self._parts
        parts.questions.remove(root)
        self._parked_configs.pop(root, None)
        channel = await parts.channels.channel_of(root)
        if isinstance(channel, Failure):
            return channel
        self._gave_way[root] = _GaveWay(until, channel, self._newest_picked)
        return None

    async def _use_up_children_rows(
        self, root: str, asking: str | None
    ) -> Failure | None:
        # Once its root's turn is over, a child's row answers nothing, but
        # the row of the child whose question is open may be its answer.
        # Your answer is told so under the root before it is used up: a
        # kill between the two puts the same notice again, which the
        # outbox keeps once. A row from the parent is used up silently.
        deps = self._parts.deps
        pending = await deps.inbox.pending()
        if isinstance(pending, Failure):
            return pending
        for entry in pending:
            child = entry.inbound.conversation
            if child in (root, asking):
                continue
            found = await self._roots.root_of_row(entry.inbound)
            if isinstance(found, Failure):
                return found
            if found != root:
                continue
            events = await deps.log.read(child, 0)
            if isinstance(events, Failure):
                return events
            notice = late_notice(root, entry.inbound, events)
            told = None if notice is None else await deps.outbox.enqueue(notice)
            if isinstance(told, Failure):
                return told
            seq = events[-1].seq if events else 0
            marked = await deps.inbox.mark_routed(entry.inbox_id, child, seq)
            if isinstance(marked, Failure):
                return marked
        return None

    async def _park(self, session_id: str, waiting: Waiting) -> Failure | None:
        parts = self._parts
        parts.ready.park(session_id, waiting.until)
        asking = waiting.question.session_id
        if asking != session_id:
            self._child_asking[session_id] = asking
        if waiting.portable_config_id is not None:
            self._parked_configs[session_id] = waiting.portable_config_id
        name = await parts.channels.channel_of(session_id)
        if isinstance(name, Failure):
            return name
        if name is not None:
            parts.questions.put(session_id, name, waiting.question)
        rows = await parts.deps.outbox.rows_of(asking)
        if isinstance(rows, Failure):
            return rows
        if any(
            row.out_id == waiting.question.out_id and row.state == "sent"
            for row in rows
        ):
            # Sent before this process started, or a question the sender
            # has not got to yet would still be due.
            return await parts.sender.show_again(waiting.question)
        return None

    def _next_look(self, lapses: str | None) -> str:
        look = utc_text(self._parts.deps.clock.now() + SIGN_IN_LOOK)
        return look if lapses is None else min(look, lapses)

    def _park_unasked(
        self,
        session_id: str,
        paused: Holding | AwaitingModel | AwaitingSignIn,
        until: str | None,
    ) -> None:
        # No question was put, so none is shown. Only a row of the child
        # that waits, or one that ends the root's run, wakes a root whose child
        # waits, as for a child's question, since the root's turn would carry
        # the child on.
        self._parts.ready.park(session_id, until)
        if paused.session_id != session_id:
            self._child_asking[session_id] = paused.session_id
        if paused.portable_config_id is None:
            self._parked_configs.pop(session_id, None)
        else:
            self._parked_configs[session_id] = paused.portable_config_id


def _waiting_on(turned: TurnEnd | Paused | None) -> str | None:
    # The session whose question is open, whose call is held, or whose run
    # waits for a model or a sign-in.
    if isinstance(turned, Waiting):
        return turned.question.session_id
    if isinstance(turned, (Holding, AwaitingModel, AwaitingSignIn)):
        return turned.session_id
    return None


def _own(session_id: str, rows: Sequence[InboxEntry]) -> list[InboxEntry]:
    # The rows of the session itself, not its child's: a child's rows are
    # its root's run's to carry, so they never start or end a copy's turn.
    return [row for row in rows if row.inbound.conversation == session_id]


def _undo_pending(events: Sequence[Event]) -> bool | Failure:
    view = view_of(events)
    if isinstance(view, Failure):
        return view
    return view.pending_undo is not None


class _Progress:
    # Shows how one turn's run is going, on a channel that can edit what it
    # showed: first some seconds in, then every few seconds, then its end.

    def __init__(
        self,
        session_id: str,
        channel: Channel,
        parts: WorkerParts,
        shown: str | None,
    ) -> None:
        self._session_id = session_id
        self._channel = channel
        self._parts = parts
        # The run whose working line is showing, from this turn or one before.
        self.shown = shown

    async def show(self) -> None:
        clock = self._parts.deps.clock
        await clock.sleep(FIRST_PROGRESS_S)
        while True:
            events = await self._parts.deps.log.read(self._session_id, 0)
            if not isinstance(events, Failure):
                run_id = open_run_id(events)
                if run_id is not None:
                    line = working_line(events, run_id, self._parts.zone())
                    await self._channel.show_progress(run_id, line)
                    self.shown = run_id
            await clock.sleep(PROGRESS_EVERY_S)

    async def finish(self) -> None:
        # Shows the end of the run shown, once it has ended. One still open
        # keeps `shown`, for the turn that carries it on.
        if self.shown is None:
            return
        events = await self._parts.deps.log.read(self._session_id, 0)
        if isinstance(events, Failure) or open_run_id(events) == self.shown:
            return
        line = finished_line(events, self.shown, self._parts.zone())
        await self._channel.show_progress(self.shown, line)
        self.shown = None
