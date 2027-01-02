"""The act runner: the steps every act goes through, and the plans a handler gives.

For every act, in this order, all but the first and the last under one
lock:

0. For an act with a slow step, such as a check over the network: look
   the request id up, and give a saved act's first result again; refuse
   what safe mode forbids; then run the step, which gives the handler.
1. Hash the arguments.
2. Look the request id up. Found with the same hash: give the first
   result again and stop. Found with another hash: refuse. Then refuse an
   act that safe mode, or the reading of the runs a kill left open,
   forbids.
3. Ask the handler for its plan: what the act would change, and the mark
   of the state it read. A handler that finds the act's end state already
   holds says so, and only the request is saved, with its result. An act
   that must not run beside a turn first waits for it to end: for every
   turn, or only for those of the act's own session. None starts again until
   its change in 6 is made.
4. Check the mark the client passed back against that state.
5. Work out how much a yes takes. Make a challenge, or check the one the
   client confirmed and use it.
6. Make the change, saved with the request id and its result. An act
   that starts long work starts its task here, once its row is saved. An
   act that writes outside the store writes first, then saves the request
   with any change the write gives; a failure after the write says the
   act was done, since the write stands.
7. Outside the lock: the act's own last step, if it has one, then answer.

A refusal before the change saves nothing and is not remembered, so the
client may try again. A store's failure is returned for the link to treat
as a fault.
"""

import asyncio
import contextlib
import dataclasses
from collections.abc import AsyncGenerator, Awaitable, Callable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import partial
from typing import Any, Protocol, cast

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.long_work import Work
from lamplighter.app.link.quiet_lanes import QuietLanes, Waits
from lamplighter.core import ProofsNow
from lamplighter.core.link import (
    ChallengeAsk,
    Challenges,
    Difference,
    LevelRow,
    level_of,
    request_hash,
)
from lamplighter.ports import (
    ActChange,
    ActStore,
    Failure,
    IdSource,
    OperationStart,
    SavedAct,
    owner_wire,
)
from lamplighter.ports.clock import Clock, utc_text
from lamplighter.ports.inbound import SavedProof
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    CALLS,
    Challenge,
    Confirm,
    ConfirmLevel,
    MarkedText,
    Operation,
    PresenceProof,
    SignatureProof,
    StrongReason,
)

# The checks of `ActStore.save` for things that must hold, its check
# that a row taken back still waits, a delete's checks that the session
# may go, and the check that a deleted thing can still come back. A plan
# that names a clash refuses with it when one of these fails.
_HOLD_CHECKS = frozenset(
    {
        "no_event_with_id",
        "no_message_waiting",
        "inbox_row_waiting",
        "outbox_row_open",
        "job_not_running",
        "log_unchanged",
        "run_open",
        "open_run",
        "effects",
        "unsent",
        "occurrences",
        "waiting_message",
        "kept_aside",
        "job_unchanged",
        "job_id_unused",
        "job_run_ended",
    }
)


@dataclass(frozen=True)
class Saved:
    """A change made in one transaction, and the act's result.

    `result` is the call's result record, built with `at_pos` 0, which the
    runner sets from the save. `clash` is what to answer when a thing the change
    says must hold no longer does: a refusal, or an answer of a change of
    nothing, saved with the request as `Unchanged`'s is.
    """

    change: ActChange
    result: object
    clash: "Refusal | Unchanged | None" = None


@dataclass(frozen=True)
class Written:
    """A change made outside the store, such as a file written whole.

    `write` makes it and gives the result record, a refusal, or a store's
    failure. The act is noted only after it, so a repeat after a kill runs
    `write` again, which must find its own end state and give it. A write
    whose act also changes the store gives a `Saved`, built from what the
    store holds once the write is made: the runner saves that change with
    the request, in one transaction.
    """

    write: Callable[[], Awaitable[object]]


@dataclass(frozen=True)
class SavedRefusal:
    """A change saved, and a refusal that tells the client the truth about it.

    The refusal's effect is `done`, so a client does not send it again, and
    a repeat gets the same refusal.
    """

    change: ActChange
    refusal: Refusal


@dataclass(frozen=True)
class Started:
    """Long work: its row saved `running` with the act, then its task started.

    The runner makes the work's id, and saves its row with `change`, the
    rest of what the act saves. The act's result is the work as it starts,
    which every call that starts long work gives as `operation`. `work`
    runs in its own task once the save is made.
    """

    work: Work
    change: ActChange = field(default_factory=ActChange)


type Way = Saved | Written | SavedRefusal | Started


@dataclass(frozen=True)
class Unchanged:
    """An act whose end state already holds, so it changes nothing.

    The runner saves only the request, with `result`, built with `at_pos`
    0. It checks no shown mark and asks for no yes: a change of nothing is
    not one a client could have missed or refused. A repeat after a kill
    that finds its first try's change made gives this, whatever level the
    act takes, so it gets the answer, not a challenge that died with the
    process. `session_id` names the session the act is about.
    """

    result: object
    session_id: str | None = None


@dataclass(frozen=True)
class Plan:
    """What a handler gives the runner: the way the act changes things, and why.

    `state` is the mark of what the act touches, as the handler read it. A
    challenge is made for it, and a confirmation for another state is
    refused. `shown` is the mark the client passed back, for an act that
    takes one. `differences` and `facts` decide the level of an act whose
    level the service decides. `statement` is what a challenge says, line
    by line. `why` says why an act the contract calls strong is strong.
    `session_id` names the session the act is about, so its delete removes
    the remembered act too.
    """

    way: Way
    state: str
    shown: str | None = None
    differences: tuple[Difference, ...] = ()
    facts: JsonObject = field(default_factory=dict[str, JsonValue])
    statement: tuple[MarkedText, ...] = ()
    why: StrongReason | None = None
    session_id: str | None = None


# An act's handler: the context, the params read into the call's record by
# the gates, and the name the client gave in `link.hello`, give a plan, a
# refusal, or a store's failure.
type ActHandler = Callable[
    [LinkContext, Any, str], Awaitable[Plan | Unchanged | Refusal | Failure]
]


@dataclass(frozen=True)
class Prepared:
    """An act with a slow step before the lock, such as a check over the network.

    `prepare` takes what a handler takes and runs before the act's lock is
    taken, since the lock is never held while waiting on the network or a
    slow program. It gives the handler to run under the lock, holding what
    it found, or a refusal or a store's failure, which ends the act with
    nothing saved. It must change nothing: it runs only while the request
    id is not saved, and what it found is thrown away when a repeat of the
    same request is saved while it runs.
    """

    prepare: Callable[
        [LinkContext, Any, str], Awaitable[ActHandler | Refusal | Failure]
    ]


# A step after the save and outside the lock. It takes the params and the
# answer, and gives the answer the client gets.
type AfterSave = Callable[
    [LinkContext, Any, JsonObject], Awaitable[JsonObject | Refusal | Failure]
]


@dataclass(frozen=True)
class ActRow:
    """One act's row in a capability's table.

    `handler` gives the plan, or is `Prepared` for an act with a slow step
    before the lock. `after_save` runs after the save, outside the lock,
    and gives the answer. It runs after a saved refusal too, given the
    refusal's wire form under `refusal`, and what it gives is dropped: the
    client gets the saved refusal. `on_repeat` answers a repeat in place
    of the saved result. `waits_for` is for an act that must not run beside a turn. It
    says which turns the act waits for and holds off, from the plan to the
    change: every one, or only those of the session its params name. The act
    is refused with `work_going_on`, and nothing saved, when a turn goes on too
    long.
    """

    handler: ActHandler | Prepared
    after_save: AfterSave | None = None
    on_repeat: AfterSave | None = None
    waits_for: Waits | None = None


@dataclass(frozen=True)
class ActLook:
    """What doing an act now would take, with nothing changed.

    `level` is how much of a yes it takes, and `lines` what a challenge would say.
    `unchanged` says that the act's end state holds already.
    """

    level: ConfirmLevel
    lines: tuple[str, ...] = ()
    unchanged: bool = False


# From the least yes to the most.
_YESES: tuple[ConfirmLevel, ...] = ("none", "press", "strong")


@dataclass
class _Hold:
    # The act lock, held for what goes on in one act and the tasks it waits for.
    on: bool = True


_HOLD: ContextVar[_Hold | None] = ContextVar("act_lock_hold", default=None)


class _ActParams(Protocol):
    # Every act's params record has these two fields.
    @property
    def request_id(self) -> str: ...

    @property
    def confirm(self) -> Confirm | None: ...


@dataclass(frozen=True)
class RunnerParts:
    """What the runner needs beside the handlers.

    `safe` says the service runs in safe mode. `reading` says whether it is
    still noting the runs a kill left open. `saved` is called after each
    change the store saved, since the store appends its events without the
    log that raises the feed's flag. `lock` is the act lock, which the
    service's own notices take too, since they write the same store. It is
    never held while waiting for a lane, a model, the network or a client.
    `ids` makes the id of each piece of long work. `on_trial` says whether this
    is a new version of the app that hasn't shown yet that it works.
    """

    acts: ActStore
    challenges: Challenges
    clock: Clock
    safe: bool
    reading: Callable[[], bool]
    saved: Callable[[], None]
    lock: asyncio.Lock
    ids: IdSource
    on_trial: Callable[[], bool] = lambda: False


class ActRunner:
    """Runs each act through the steps above, one at a time."""

    def __init__(
        self,
        context: LinkContext,
        parts: RunnerParts,
        rows: Mapping[str, ActRow],
        levels: Mapping[str, LevelRow],
    ) -> None:
        """Run the acts of `rows`, with the level rows of `levels`."""
        self._context = context
        self._parts = parts
        self._rows = rows
        self._levels = levels

    async def look(
        self, call: str, params: object, client: str
    ) -> ActLook | Refusal | Failure:
        """Say what doing the act now would take. It changes nothing."""
        refused = self._state_refusal(call)
        if refused is not None:
            return refused
        handler = self._one_step_handler(call)
        async with self._lock_held():
            plan = await handler(self._context, params, client)
        if isinstance(plan, Unchanged):
            return ActLook("none", unchanged=True)
        if not isinstance(plan, Plan):
            return plan
        level, _, lines = self._level(call, plan)
        told = tuple(line.text for line in plan.statement + lines)
        return ActLook(level, told)

    async def run_on_your_yes(
        self, call: str, params: object, client: str, given: ConfirmLevel
    ) -> JsonObject | Refusal | Failure:
        """Run an act for a chat, on the yes you gave there, and give its answer.

        `given` is how much of a yes that was. An act that takes more now is
        refused. The chat's own log holds the yes and its proof, so the saved
        act names none.
        """
        self._one_step_handler(call)
        return await self._run(call, params, client, given)

    def _one_step_handler(self, call: str) -> ActHandler:
        # An act with a slow step, or one that waits for turns to end, can't be
        # done from a chat, whose own turn goes on as it asks.
        row = self._rows[call]
        if isinstance(row.handler, Prepared) or row.waits_for is not None:
            raise ValueError(f"{call} is not an act a chat may do")
        return row.handler

    @contextlib.asynccontextmanager
    async def _lock_held(self) -> AsyncGenerator[None]:
        # An undo is an act, and it may do the act that puts a change back.
        hold = _HOLD.get()
        if hold is not None and hold.on:
            yield
            return
        async with self._parts.lock:
            hold = _Hold()
            token = _HOLD.set(hold)
            try:
                yield
            finally:
                # A task begun meanwhile has this hold too, and may live longer.
                hold.on = False
                _HOLD.reset(token)

    async def run(
        self, call: str, params: object, client: str
    ) -> JsonObject | Refusal | Failure:
        """Run one act whose params passed the gates, and give its answer.

        `client` is the name the client gave in `link.hello`, which an act
        that saves an event names it by.
        """
        return await self._run(call, params, client, None)

    async def _run(
        self, call: str, params: object, client: str, given: ConfirmLevel | None
    ) -> JsonObject | Refusal | Failure:
        row = self._rows[call]
        asked = cast(_ActParams, params)
        args_hash = request_hash(call, owner_wire.to_wire(params))
        handler = await self._handler(call, row, asked, client)
        if isinstance(handler, SavedAct):
            return await self._repeat(row, params, handler, args_hash)
        if isinstance(handler, Refusal | Failure):
            return handler
        first_time = partial(
            self._first_time, call, row, handler, asked, client, args_hash, given
        )
        async with self._lock_held():
            outcome = await self._under_lock(asked, first_time)
        if isinstance(outcome, SavedAct):
            return await self._repeat(row, params, outcome, args_hash)
        if isinstance(outcome, _RefusalSaved):
            return await self._after_refusal_saved(row, params, outcome.refusal)
        if not isinstance(outcome, _Answered):
            return outcome
        if row.after_save is None:
            return outcome.answer
        after = await row.after_save(self._context, params, outcome.answer)
        if isinstance(after, Refusal | Failure):
            # The act is saved whatever its last step met.
            return dataclasses.replace(after, effect="done")
        return after

    async def _after_refusal_saved(
        self, row: ActRow, params: object, told: Refusal
    ) -> Refusal:
        # A saved refusal saved a change too, such as a message kept at the
        # day's cap, so the last step runs for it as well, as for a result.
        # The client gets the saved refusal whatever the step gives back.
        if row.after_save is not None:
            wire = owner_wire.to_wire(told)
            await row.after_save(self._context, params, {"refusal": wire})
        return told

    async def _handler(
        self, call: str, row: ActRow, asked: _ActParams, client: str
    ) -> ActHandler | SavedAct | Refusal | Failure:
        # The handler to run under the lock: the row's own, or the one its
        # slow step gives. A step is not run for an act saved before, or
        # one safe mode refuses, as it would be thrown away.
        if not isinstance(row.handler, Prepared):
            return row.handler
        found = await self._parts.acts.find(asked.request_id)
        if found is not None:
            return found
        refused = self._state_refusal(call)
        if refused is not None:
            return refused
        return await row.handler.prepare(self._context, asked, client)

    async def _under_lock(
        self,
        asked: _ActParams,
        first_time: Callable[
            [], Awaitable["_Answered | _RefusalSaved | Refusal | Failure"]
        ],
    ) -> "SavedAct | _Answered | _RefusalSaved | Refusal | Failure":
        # The act saved under this request id before, or this act done now.
        found = await self._parts.acts.find(asked.request_id)
        if found is not None:
            return found
        return await first_time()

    async def _first_time(
        self,
        call: str,
        row: ActRow,
        handler: ActHandler,
        asked: _ActParams,
        client: str,
        args_hash: str,
        given: ConfirmLevel | None,
    ) -> "_Answered | _RefusalSaved | Refusal | Failure":
        refused = self._state_refusal(call)
        if refused is not None:
            return refused
        done = partial(
            self._planned_and_done, call, handler, asked, client, args_hash, given
        )
        if row.waits_for is None:
            return await done()
        lanes = self._context.own.get(QuietLanes)
        session_id = _session_of(asked)
        return await lanes.held(self._context, done, row.waits_for, session_id)

    async def _planned_and_done(
        self,
        call: str,
        handler: ActHandler,
        asked: _ActParams,
        client: str,
        args_hash: str,
        given: ConfirmLevel | None,
    ) -> "_Answered | _RefusalSaved | Refusal | Failure":
        plan = await handler(self._context, asked, client)
        if isinstance(plan, Unchanged):
            return await self._unchanged(call, plan, asked, args_hash)
        if not isinstance(plan, Plan):
            return plan
        if plan.shown is not None and plan.shown != plan.state:
            return refusal(
                "changed_since_shown", "It changed since you saw it. Look again."
            )
        proof = (
            self._confirmed(call, asked.confirm, plan, args_hash)
            if given is None
            else self._enough(call, plan, given)
        )
        if isinstance(proof, Refusal):
            return proof
        if proof is not None and proof.key is not None:
            counted = await self._context.key_used(proof.key, self._now())
            if counted is not None:
                return counted
        act = _Unsaved(
            asked.request_id,
            call,
            args_hash,
            proof,
            plan.session_id,
            _asked_with(asked),
        )
        return await self._change(plan.way, act)

    async def _unchanged(
        self, call: str, plan: Unchanged, asked: _ActParams, args_hash: str
    ) -> "_Answered | Failure":
        # Nothing changed, so no mark moved and the feed has nothing new.
        act = _Unsaved(
            asked.request_id,
            call,
            args_hash,
            None,
            plan.session_id,
            _asked_with(asked),
        )
        return await self._noted(act, plan.result)

    async def _noted(self, act: "_Unsaved", result: object) -> "_Answered | Failure":
        # Only the request is saved, with its answer.
        saved = _without_pos(result)
        pos = await self._parts.acts.note(act.saved({"result": saved}, self._now()))
        if isinstance(pos, Failure):
            return pos
        return _Answered({**saved, "at_pos": pos})

    async def _clashed(
        self, failure: Failure, clash: "Refusal | Unchanged | None", act: "_Unsaved"
    ) -> "_Answered | Refusal | Failure":
        # A save refused because a thing it held to moved answers with the
        # plan's clash. Any other failure stays the failure it is.
        check = failure.detail.get("check")
        if clash is None or failure.kind != "conflict" or check not in _HOLD_CHECKS:
            return failure
        if isinstance(clash, Refusal):
            return clash
        # Nothing was changed, as the end state already held: the request
        # is saved with that answer, so a repeat gets it too.
        return await self._noted(act, clash.result)

    def _state_refusal(self, call: str) -> Refusal | None:
        # If a new version turns out not to work, what is saved is put back as it
        # was before it, and a message taken now would be lost.
        if self._parts.on_trial():
            return refusal("not_ready", "A new version of Lamplighter is starting.")
        # Only acts that would run work now are refused; a message is kept.
        if CALLS[call].safe_mode != "refused":
            return None
        if self._parts.safe:
            return refusal("safe_mode", "The service is in safe mode.")
        if self._parts.reading():
            return refusal(
                "not_ready", "The service is still reading the runs that were cut off."
            )
        return None

    def _enough(self, call: str, plan: Plan, given: ConfirmLevel) -> None | Refusal:
        # The state may have moved since the chat asked, so the act may take more.
        level, _, _ = self._level(call, plan)
        if _YESES.index(level) <= _YESES.index(given):
            return None
        return refusal("challenge_gone", "This now needs a different confirmation.")

    def _confirmed(
        self, call: str, confirm: Confirm | None, plan: Plan, args_hash: str
    ) -> SavedProof | None | Refusal:
        # The proof a yes was given with, None when no yes was needed, or
        # the refusal: a new challenge, or the confirmation's own refusal.
        found, why, lines = self._level(call, plan)
        proofs = self._context.proofs()
        level = proofs.level(found)
        if level == "none":
            return None
        challenges = self._parts.challenges
        if confirm is None:
            accepts = proofs.for_acts if level == "strong" else ()
            ask = ChallengeAsk(level, why, plan.statement + lines, accepts)
            made = challenges.make(ask, call, args_hash, plan.state)
            return _needs_confirmation(made)
        challenge = challenges.check(confirm.challenge, args_hash, plan.state)
        if isinstance(challenge, Refusal):
            return challenge
        # The state's mark held, but a fact the level reads moved, such as
        # the session reading outside text, or a key was anchored or the
        # last one taken out: ask again at the level the act takes now, for
        # the proof taken now, so a press never confirms a strong act and
        # the app's word never stands in for a signature.
        if challenge.level != level or challenge.accepts != (
            proofs.for_acts if level == "strong" else ()
        ):
            challenges.use(challenge.id)
            return refusal(
                "challenge_gone", "This now needs a different confirmation. Ask again."
            )
        proof = _proof_of(challenge, confirm, proofs)
        if isinstance(proof, Refusal):
            return proof
        # Used only now, and the change follows under the same lock.
        challenges.use(challenge.id)
        return proof

    def _level(
        self, call: str, plan: Plan
    ) -> tuple[ConfirmLevel, StrongReason | None, tuple[MarkedText, ...]]:
        confirm = CALLS[call].confirm
        if confirm == "strong":
            return "strong", plan.why, ()
        if confirm != "service":
            # `none`, or `press`: the request is the press.
            return "none", None, ()
        # An act with no row yet is classed by the rule for every field it
        # does not name: strong.
        found = level_of(self._levels.get(call, {}), plan.differences, plan.facts)
        why: StrongReason | None = "adds_power" if found.level == "strong" else None
        return found.level, why, found.lines

    async def _change(
        self, way: Way, act: "_Unsaved"
    ) -> "_Answered | _RefusalSaved | Refusal | Failure":
        acts = self._parts.acts
        match way:
            case Saved(change=change, result=result, clash=clash):
                saved = _without_pos(result)
                pos = await acts.save(act.saved({"result": saved}, self._now()), change)
                if isinstance(pos, Failure):
                    return await self._clashed(pos, clash, act)
                self._changed()
                return _Answered({**saved, "at_pos": pos})
            case Written(write=write):
                result = await write()
                if isinstance(result, Refusal | Failure):
                    return result
                if isinstance(result, Saved):
                    return await self._saved_after_write(result, act)
                self._context.signals.every_collection_changed()
                saved = _without_pos(result)
                pos = await acts.note(act.saved({"result": saved}, self._now()))
                if isinstance(pos, Failure):
                    # The write is made: the client must not read "nothing
                    # changed". Its repeat writes the same end state again.
                    return dataclasses.replace(pos, effect="done")
                return _Answered({**saved, "at_pos": pos})
            case Started(work=work, change=change):
                return await self._started(work, change, act)
            case SavedRefusal(change=change, refusal=told):
                told = dataclasses.replace(told, effect="done")
                wire = owner_wire.to_wire(told)
                pos = await acts.save(act.saved({"refusal": wire}, self._now()), change)
                if isinstance(pos, Failure):
                    return pos
                self._changed()
                return _RefusalSaved(told)

    async def _saved_after_write(
        self, written: Saved, act: "_Unsaved"
    ) -> "_Answered | Refusal | Failure":
        # The write is made, so whatever the save gives, the client must
        # not read "nothing changed": a clash or a failure is `done`, and
        # its repeat writes the same end state again, then saves.
        saved = _without_pos(written.result)
        now = self._now()
        pos = await self._parts.acts.save(
            act.saved({"result": saved}, now), written.change
        )
        if isinstance(pos, Failure):
            self._context.signals.every_collection_changed()
            told = await self._clashed(pos, written.clash, act)
            if isinstance(told, _Answered):
                return told
            return dataclasses.replace(told, effect="done")
        self._changed()
        return _Answered({**saved, "at_pos": pos})

    async def _started(
        self, work: Work, change: ActChange, act: "_Unsaved"
    ) -> "_Answered | Failure":
        now = self._now()
        start = OperationStart(
            operation_id=self._parts.ids.new_id(),
            started_by=act.call,
            started_at=now,
            params=act.params,
            session_id=act.session_id,
        )
        operation = Operation(
            id=start.operation_id,
            started_by=start.started_by,
            state="running",
            started_at=start.started_at,
        )
        saved = {"operation": owner_wire.to_wire(operation)}
        with_row = dataclasses.replace(change, operations=(*change.operations, start))
        pos = await self._parts.acts.save(act.saved({"result": saved}, now), with_row)
        if isinstance(pos, Failure):
            return pos
        # Started before the lock is let go, so a cancel that follows this
        # act always finds the task.
        self._context.operations.start(start.operation_id, work)
        self._changed()
        return _Answered({**saved, "at_pos": pos})

    def _changed(self) -> None:
        # The store saved the change: the feed reads its events, and any
        # collection's mark may have moved with it.
        self._parts.saved()
        self._context.signals.every_collection_changed()

    async def _repeat(
        self, row: ActRow, params: object, found: SavedAct, args_hash: str
    ) -> JsonObject | Refusal | Failure:
        if found.args_hash != args_hash:
            return refusal(
                "same_request_differs",
                "That request id was used for a different request.",
            )
        saved = cast(dict[str, JsonValue], found.result)
        if "refusal" in saved:
            return _saved_refusal(saved["refusal"])
        result = cast(dict[str, JsonValue], saved["result"])
        if row.on_repeat is not None:
            return await row.on_repeat(self._context, params, result)
        # The newest place now is at or after the act's own, so a client that
        # has applied it has seen the act.
        pos = await self._context.log.head()
        if isinstance(pos, Failure):
            return pos
        return {**result, "at_pos": pos}

    def _now(self) -> str:
        return utc_text(self._parts.clock.now())


@dataclass(frozen=True)
class _Answered:
    answer: JsonObject


@dataclass(frozen=True)
class _RefusalSaved:
    refusal: Refusal


@dataclass(frozen=True)
class _Unsaved:
    request_id: str
    call: str
    args_hash: str
    proof: SavedProof | None
    session_id: str | None
    params: JsonObject

    def saved(self, result: JsonValue, at: str) -> SavedAct:
        return SavedAct(
            request_id=self.request_id,
            call=self.call,
            args_hash=self.args_hash,
            result=result,
            saved_at=at,
            proof=self.proof,
            session_id=self.session_id,
        )


def _needs_confirmation(challenge: Challenge) -> Refusal:
    asked = refusal("confirmation_needed", "This needs your confirmation.")
    return dataclasses.replace(asked, challenge=challenge)


def _proof_of(
    challenge: Challenge, confirm: Confirm, proofs: ProofsNow
) -> SavedProof | None | Refusal:
    # A press needs no proof: sending the confirmation is the press. A
    # signature must be by an enrolled key over the challenge's own text,
    # which is saved beside it so it can be checked again later.
    if challenge.level != "strong":
        return None
    proof = confirm.proof
    refused = refusal("proof_refused", "That proof is not one this service takes.")
    if proof is None or proof.kind not in challenge.accepts:
        return refused
    match proof:
        case PresenceProof():
            return SavedProof(kind="presence", by=proof.by)
        case SignatureProof() if challenge.sign is not None and proofs.signed(
            proof.key, proof.signature, challenge.sign
        ):
            return SavedProof(
                kind="signature",
                key=proof.key,
                signature=proof.signature,
                signed_text=challenge.sign,
            )
        case _:
            return refused


def _asked_with(asked: _ActParams) -> JsonObject:
    # What the act was asked to do, as long work's row keeps it: without
    # the request id, which the act's own row keeps, and without the
    # confirmation, whose proof is the act's.
    wire = owner_wire.to_wire(asked)
    wire.pop("request_id", None)
    wire.pop("confirm", None)
    return wire


def _session_of(asked: _ActParams) -> str | None:
    # The session the act is for, for one whose params name a session.
    session = owner_wire.to_wire(asked).get("session")
    return session if isinstance(session, str) else None


def _without_pos(result: object) -> dict[str, JsonValue]:
    # The result is saved without its place in the log: the first answer
    # takes it from the save, a repeat from the log as it is then.
    wire = owner_wire.to_wire(result)
    del wire["at_pos"]
    return wire


def _saved_refusal(saved: JsonValue) -> Refusal | Failure:
    found = owner_wire.read_result(Refusal, saved)
    if isinstance(found, Refusal):
        return found
    # The runner wrote it, so a refusal that does not read back is a store
    # that changed under it.
    return Failure(
        kind="fatal",
        effect="none",
        message="A saved refusal does not read back.",
        source="act_runner",
    )
