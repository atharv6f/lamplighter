"""Works on your comments on artifacts: which go now, and what each helper does."""

import asyncio
import dataclasses
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Literal

from lamplighter.core.artifact_known import ArtifactReader, may_know_artifact
from lamplighter.core.artifact_parts import ArtifactParts
from lamplighter.core.chat_session import Wake
from lamplighter.core.comment_change import CommentChange, CommentTools
from lamplighter.core.comment_end import CommentEnd, comment_end
from lamplighter.core.comment_landing import Landing, land, save_answer
from lamplighter.core.comment_message import (
    CommentWork,
    comment_message,
    comment_message_id,
)
from lamplighter.core.comment_order import CommentReach, next_to_start
from lamplighter.core.comment_spec import comment_spec
from lamplighter.core.comment_tab import CommentedTab, commented_tab
from lamplighter.core.comment_texts import (
    CANNOT_CHANGE,
    NO_MODEL,
    NOTHING_THERE,
    PART_GONE,
    PART_TAKEN_OUT,
    TOO_LONG,
)
from lamplighter.core.live_path import live_path
from lamplighter.core.model_choice import route_for
from lamplighter.core.model_wait import AwaitingModel
from lamplighter.core.observers import Observers
from lamplighter.core.right_of_way import GaveWay, GivesWay, RightOfWay
from lamplighter.core.route_step import profiles
from lamplighter.core.run_configs import TurnParts
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_turn import run_turn
from lamplighter.core.sent_out_things import sent_out_things
from lamplighter.core.session_model import (
    model_now,
    starts_on_this_mac,
    with_chat_model,
)
from lamplighter.core.session_privacy import kept_now, session_is_kept
from lamplighter.core.turned import PAUSED
from lamplighter.ports import (
    COMMENT_CHANNEL,
    USER_MESSAGE,
    ArtifactAt,
    ArtifactComment,
    ByRun,
    CommentState,
    Event,
    Failure,
    comment_session_id,
    inbound_event_id,
    run_asker,
    utc_text,
)

_log = logging.getLogger(__name__)

# How long the desk waits for a wake before it looks again. A model that came,
# or a line another process saved, wakes nobody.
LOOK_S = 15.0

# What one pass over a comment came to: it has its answer, it goes on at once,
# or it waits for a chat, for your Resume or for a model.
type _Step = Literal["over", "go_on", "wait"]


@dataclass(frozen=True)
class CommentParts:
    """What the desk works with.

    `run_parts(events, kept_here)` gives the spec and the parts of a chat's
    turn, which a helper's are built from. `changed` is called after an
    answer. `watch(comment_id, since)` gives what watches each turn of a
    comment's helper, and `unwatch(comment_id)` is called once none works on it.
    """

    deps: Deps
    run_parts: Callable[[Sequence[Event], bool], Awaitable[TurnParts | Failure]]
    artifacts: ArtifactParts
    way: RightOfWay
    changed: Callable[[], None]
    watch: Callable[[str, str], Observers]
    unwatch: Callable[[str], None]


@dataclass
class _Seen:
    # What one look at the comments has read, so that many on one artifact or
    # in one long chat read it once. The next look reads afresh.
    artifacts: dict[str, ArtifactAt | None] = field(
        default_factory=dict[str, ArtifactAt | None]
    )
    here: dict[tuple[str | None, str], bool] = field(
        default_factory=dict[tuple[str | None, str], bool]
    )


class CommentDesk:
    """Works on every comment that has no answer yet, several at once.

    Callers can rely on this:

    - The saved comments are the only list of work, so one saved before a
      kill is worked on after it. Nothing is kept here that a new desk could
      not find again.
    - A comment waits while an earlier one may change the same part.
    - A helper changes nothing. Its change and its answer are saved in one
      write once it has ended, or neither is.
    - While a chat's turn uses the model on this Mac, no helper calls it, and
      while you have all other work paused, none runs.
    - `at_work` gives the comments being worked on now.
    - Once `let_go` returns, no helper works on that comment, and none starts
      until `take_up`. A comment is let go while it is deleted.
    - A store's failure ends `run`, once the helpers at work are stopped.
    """

    def __init__(self, parts: CommentParts) -> None:
        """Start with nothing at work."""
        self._parts = parts
        self._artifacts = parts.artifacts
        self._tasks: dict[str, asyncio.Task[Failure | None]] = {}
        self._let_go: set[str] = set()
        self.wake = Wake()

    def at_work(self) -> frozenset[str]:
        """Give the ids of the comments being worked on now."""
        return frozenset(self._tasks)

    async def let_go(self, comment_id: str) -> None:
        """Stop the comment's helper, and start none for it until `take_up`."""
        self._let_go.add(comment_id)
        task = self._tasks.get(comment_id)
        if task is not None:
            task.cancel()
            await asyncio.wait([task])
            # A helper stopped before its first step wakes nobody itself, and
            # others may wait for its part.
            self.wake.wake()

    def take_up(self, comment_id: str) -> None:
        """Work on the comment again, if it waits for an answer."""
        self._let_go.discard(comment_id)
        self.wake.wake()

    async def run(self) -> Failure:
        """Work on the comments until a store fails."""
        try:
            while True:
                self.wake.clear()
                failed = self._put_away() or await self._start_more()
                if failed is not None:
                    return failed
                await self.wake.wait_at_most(LOOK_S, self._parts.deps.clock)
        finally:
            await self._stop_all()

    async def _stop_all(self) -> None:
        # What each helper has saved stays, and the next desk goes on from it.
        tasks = tuple(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()

    def _put_away(self) -> Failure | None:
        # `result` raises what a bug raised in a helper's turn.
        for comment_id, task in tuple(self._tasks.items()):
            if task.done():
                del self._tasks[comment_id]
                if task.cancelled():
                    # Its comment was let go.
                    continue
                failed = task.result()
                if failed is not None:
                    return failed
        return None

    async def _start_more(self) -> Failure | None:
        way = self._parts.way
        if way.paused():
            return None
        waiting = await self._artifacts.comments.waiting()
        if isinstance(waiting, Failure):
            return waiting
        reaches: list[CommentReach] = []
        seen = _Seen()
        for comment in waiting:
            reach = await self._reach(comment, seen)
            if isinstance(reach, Failure):
                return reach
            if reach is not None:
                reaches.append(reach)
        here = {reach.comment_id for reach in reaches if reach.here}
        for comment_id in next_to_start(reaches, self.at_work()):
            if comment_id in self._let_go or (comment_id in here and way.is_taken()):
                continue
            self._tasks[comment_id] = asyncio.ensure_future(self._work_on(comment_id))
        return None

    async def _reach(
        self, comment: ArtifactComment, seen: _Seen
    ) -> CommentReach | None | Failure:
        artifact_id = comment.artifact_id
        if artifact_id not in seen.artifacts:
            found = await self._artifacts.library.get(artifact_id)
            if isinstance(found, Failure):
                return found
            seen.artifacts[artifact_id] = found
        at = seen.artifacts[artifact_id]
        if at is None:
            return None
        if at.head.type not in self._artifacts.forms:
            # It is only told that nothing here can work on it.
            return CommentReach(comment.comment_id, artifact_id, frozenset(), False)
        here = await self._is_here(comment, at, seen)
        if isinstance(here, Failure):
            return here
        tabbed = await commented_tab(comment, at, self._artifacts.library)
        if isinstance(tabbed, Failure):
            return tabbed
        scope = await self._scope(tabbed)
        if isinstance(scope, Failure):
            return scope
        parts = None if comment.part_id is None else frozenset(scope)
        return CommentReach(comment.comment_id, artifact_id, parts, here)

    async def _is_here(
        self, comment: ArtifactComment, at: ArtifactAt, seen: _Seen
    ) -> bool | Failure:
        # Whether its helper's model is on this Mac.
        asked = (comment.session_id, at.head.artifact_id)
        if asked not in seen.here:
            spec = await self._chat_spec(comment, at)
            if isinstance(spec, Failure) and spec.kind != "needs_user":
                return spec
            seen.here[asked] = not isinstance(spec, Failure) and _runs_here(spec)
        return seen.here[asked]

    async def _work_on(self, comment_id: str) -> Failure | None:
        # One that has to wait wakes nobody, or the desk would start it again
        # at once, and again.
        waits = False
        try:
            step = await self._steps(comment_id)
            waits = step == "wait"
            return step if isinstance(step, Failure) else None
        finally:
            self._parts.unwatch(comment_id)
            if not waits:
                self.wake.wake()

    async def _steps(self, comment_id: str) -> Literal["over", "wait"] | Failure:
        # Read afresh at each step: you may type, delete or send the chat out while
        # the helper works.
        while True:
            comment = await self._artifacts.comments.get(comment_id)
            if isinstance(comment, Failure):
                return comment
            if comment is None or comment.lines[-1].state != "waiting":
                return "over"
            at = await self._artifacts.library.get(comment.artifact_id)
            if isinstance(at, Failure):
                return at
            if at is None or at.head.deleted_at is not None:
                return "over"
            step = await self._step(comment, at)
            if step == "over":
                self._parts.changed()
            if step != "go_on":
                return step

    async def _step(self, comment: ArtifactComment, at: ArtifactAt) -> _Step | Failure:
        # None is taken for a type with no form, but an older version of the
        # code may find one that a newer one took.
        if at.head.type not in self._artifacts.forms:
            return await self._say(comment, at, "asks", CANNOT_CHANGE)
        tabbed = await commented_tab(comment, at, self._artifacts.library)
        if isinstance(tabbed, Failure):
            return tabbed
        scope = await self._scope(tabbed)
        if isinstance(scope, Failure):
            return scope
        if not scope:
            return await self._say(comment, at, "done", _why_nothing(comment))
        return await self._step_on(
            comment, CommentWork(tabbed.comment, tabbed.at, scope, 1)
        )

    async def _step_on(
        self, comment: ArtifactComment, first: CommentWork
    ) -> _Step | Failure:
        # The next step of a comment that a helper can answer. `first` is its
        # first try.
        parts, at = self._parts, first.at
        session_id = comment_session_id(comment.comment_id)
        events = await parts.deps.log.read(session_id, 0)
        if isinstance(events, Failure):
            return events
        attempt = await self._newest_attempt(comment)
        if isinstance(attempt, Failure):
            return attempt
        if attempt == 0:
            return await self._send(first)
        message_id = comment_message_id(
            comment.comment_id, comment.lines[-1].number, attempt
        )
        change = await self._change(comment, message_id, events)
        if isinstance(change, Failure):
            return change
        end = comment_end(events, message_id)
        if isinstance(end, Failure):
            return end
        if end is None:
            return await self._turn(comment, at, change, events)
        landed = await self._land(comment, at, change, end, attempt)
        if landed != "try_again":
            return landed
        return await self._send(dataclasses.replace(first, attempt=attempt + 1))

    async def _land(
        self,
        comment: ArtifactComment,
        at: ArtifactAt,
        change: CommentChange,
        end: CommentEnd,
        attempt: int,
    ) -> Literal["over", "try_again"] | Failure:
        kept_here = await self._is_kept(comment, at)
        if isinstance(kept_here, Failure):
            return kept_here
        by = ByRun(comment_session_id(comment.comment_id), end.run_id)
        # A kept artifact stays kept, whichever model wrote in it.
        asker = run_asker(kept_here or at.head.kept_here)
        landing = Landing(comment, change, end, attempt, by, asker)
        return await land(landing, self._artifacts.store, self._artifacts.comments)

    async def _newest_attempt(self, comment: ArtifactComment) -> int | Failure:
        # The tries are numbered with no gap, so the first one the inbox does
        # not know ends the count. 0 when none was sent.
        attempt = 0
        while True:
            message_id = comment_message_id(
                comment.comment_id, comment.lines[-1].number, attempt + 1
            )
            found = await self._parts.deps.inbox.session_of(COMMENT_CHANNEL, message_id)
            if isinstance(found, Failure):
                return found
            if found is None:
                return attempt
            attempt += 1

    async def _send(self, work: CommentWork) -> _Step | Failure:
        parts = self._parts
        kept_here = await self._is_kept(work.comment, work.at)
        if isinstance(kept_here, Failure):
            return kept_here
        form = self._artifacts.forms[work.at.head.type]
        now = utc_text(parts.deps.clock.now())
        message = comment_message(work, form, kept_here, now)
        if message is None:
            return await self._say(work.comment, work.at, "asks", TOO_LONG)
        sent = await parts.deps.inbox.accept(message)
        return sent if isinstance(sent, Failure) else "go_on"

    async def _change(
        self, comment: ArtifactComment, message_id: str, events: Sequence[Event]
    ) -> CommentChange | Failure:
        # What the helper may change, as the message showed it. The message is
        # in the log once its run has begun, and in the inbox before that.
        version = _shown_version(events, message_id)
        if version is None:
            pending = await self._parts.deps.inbox.pending()
            if isinstance(pending, Failure):
                return pending
            version = next(
                row.inbound.commented.version
                for row in pending
                if row.inbound.native_id == message_id
                and row.inbound.channel == COMMENT_CHANNEL
                and row.inbound.commented is not None
            )
        at = await self._artifacts.library.get_at(comment.artifact_id, version)
        if isinstance(at, Failure):
            return at
        if at is None:
            raise ValueError("an artifact keeps every version a helper was shown")
        tabbed = await commented_tab(comment, at, self._artifacts.library)
        if isinstance(tabbed, Failure):
            return tabbed
        scope = await self._scope(tabbed)
        if isinstance(scope, Failure):
            return scope
        form = self._artifacts.forms[tabbed.at.head.type]
        part_id = tabbed.comment.part_id
        return CommentChange(form, tabbed.at, scope, part_id, message_id)

    async def _turn(
        self,
        comment: ArtifactComment,
        at: ArtifactAt,
        change: CommentChange,
        events: Sequence[Event],
    ) -> _Step | Failure:
        parts = self._parts
        kept_here = await self._is_kept(comment, at)
        if isinstance(kept_here, Failure):
            return kept_here
        turn = await parts.run_parts(events, kept_here)
        if isinstance(turn, Failure):
            if turn.kind != "needs_user":
                return turn
            return await self._say(comment, at, "asks", NO_MODEL)
        chat = await self._with_model(turn.spec, comment)
        if isinstance(chat, Failure):
            return chat
        deps = dataclasses.replace(
            turn.deps,
            tools=CommentTools(change),
            # What it writes is shown only as its answer, once that is saved.
            observers=parts.watch(comment.comment_id, utc_text(parts.deps.clock.now())),
            way=GivesWay(parts.way),
        )
        session_id = comment_session_id(comment.comment_id)
        turned = await run_turn(session_id, comment_spec(chat, change.form), deps)
        if isinstance(turned, Failure):
            return turned
        if isinstance(turned, GaveWay | AwaitingModel):
            return "wait"
        if turned is None or isinstance(turned, PAUSED):
            raise ValueError("a comment's helper has nothing to ask and no other work")
        return "go_on"

    async def _chat_spec(
        self, comment: ArtifactComment, at: ArtifactAt
    ) -> RunSpec | Failure:
        kept_here = await self._works_on_kept(comment, at)
        if isinstance(kept_here, Failure):
            return kept_here
        turn = await self._parts.run_parts((), kept_here)
        if isinstance(turn, Failure):
            return turn
        return await self._with_model(turn.spec, comment)

    async def _with_model(
        self, spec: RunSpec, comment: ArtifactComment
    ) -> RunSpec | Failure:
        # The model you set for the chat beside the artifact, or your main one.
        if comment.session_id is None:
            return spec
        name = await model_now(comment.session_id, self._parts.deps.log)
        return name if isinstance(name, Failure) else with_chat_model(spec, name)

    async def _is_kept(
        self, comment: ArtifactComment, at: ArtifactAt
    ) -> bool | Failure:
        """Say whether the comment's helper, and all it writes, is kept here.

        It is once a try of it was, or its message waits for such a try: a
        change of your main model must not move those words elsewhere.
        """
        kept = await self._works_on_kept(comment, at)
        if isinstance(kept, Failure) or kept:
            return kept
        session_id = comment_session_id(comment.comment_id)
        events = await self._parts.deps.log.read(session_id, 0)
        if isinstance(events, Failure):
            return events
        pending = await self._parts.deps.inbox.pending()
        if isinstance(pending, Failure):
            return pending
        waits = [r.inbound for r in pending if r.inbound.conversation == session_id]
        if session_is_kept(events) or any(each.kept_here for each in waits):
            return True
        spec = await self._chat_spec(comment, at)
        if isinstance(spec, Failure):
            # With no model to run on, nothing is written that must be kept.
            return False if spec.kind == "needs_user" else spec
        return starts_on_this_mac(spec)

    async def _works_on_kept(
        self, comment: ArtifactComment, at: ArtifactAt
    ) -> bool | Failure:
        # Whether the artifact, or the chat beside it, is kept from the models
        # elsewhere. The artifacts of a chat you sent out went with it.
        if comment.session_id is None:
            return at.head.kept_here
        log = self._parts.deps.log
        events = await log.read(comment.session_id, 0)
        if isinstance(events, Failure):
            return events
        kept_here = await kept_now(comment.session_id, events, log)
        if isinstance(kept_here, Failure) or kept_here:
            return kept_here
        reader = ArtifactReader(
            comment.session_id, False, sent_out_things(live_path(events))
        )
        known = await may_know_artifact(self._artifacts, at.head, reader, log)
        return known if isinstance(known, Failure) else not known

    async def _scope(self, tabbed: CommentedTab) -> tuple[str, ...] | Failure:
        """Give the parts the comment may change: its own, and those it added.

        So a reply such as "make them shorter" reaches all three paragraphs
        that the comment made of one.
        """
        comment, at = tabbed.comment, tabbed.at
        form = self._artifacts.forms[at.head.type]
        if comment.part_id is None:
            return form.scope(at, None)
        found = set(form.scope(at, comment.part_id))
        library, artifact_id = self._artifacts.library, comment.artifact_id
        for version in _landed(comment):
            before = await library.get_at(artifact_id, version - 1)
            after = await library.get_at(artifact_id, version)
            if isinstance(before, Failure):
                return before
            if isinstance(after, Failure):
                return after
            if before is not None and after is not None:
                old = {part.part_id for part in before.parts}
                found |= {p.part_id for p in after.parts} - old
        return tuple(part.part_id for part in at.parts if part.part_id in found)

    async def _say(
        self,
        comment: ArtifactComment,
        at: ArtifactAt,
        state: CommentState,
        words: str,
    ) -> Literal["over"] | Failure:
        # A line from code, with no run behind it: the helper's session stands
        # in for the run's id.
        kept_here = await self._is_kept(comment, at)
        if isinstance(kept_here, Failure):
            return kept_here
        session_id = comment_session_id(comment.comment_id)
        by = ByRun(session_id, session_id)
        asker = run_asker(kept_here or at.head.kept_here)
        return await save_answer(
            self._artifacts.comments, comment, state, words, by, asker, False
        )


def _why_nothing(comment: ArtifactComment) -> str:
    # What to say when there is no part the comment could change.
    if _landed(comment):
        return PART_TAKEN_OUT
    return NOTHING_THERE if comment.part_id is None else PART_GONE


def _landed(comment: ArtifactComment) -> tuple[int, ...]:
    # The versions the comment's helper made. An Undo makes one too, and adds
    # nothing of the helper's.
    return tuple(
        line.landed_in
        for line in comment.lines
        if line.landed_in is not None and line.state == "done"
    )


def _runs_here(spec: RunSpec) -> bool:
    route = route_for(spec.routes, spec.kept_here)
    return profiles(spec)[route.models[0]].stays_on_mac


def _shown_version(events: Sequence[Event], message_id: str) -> int | None:
    message = inbound_event_id(COMMENT_CHANNEL, message_id)
    for event in events:
        if event.type == USER_MESSAGE and event.event_id == message:
            commented = event.payload.get("commented")
            version = commented.get("version") if isinstance(commented, dict) else None
            return version if isinstance(version, int) else None
    return None
