"""The act runner: the steps every act goes through, and the plans a handler gives.

For every act, in this order, all but the last under one lock:

1. Hash the arguments.
2. Look the request id up. Found with the same hash: give the first
   result again and stop. Found with another hash: refuse. Then refuse an
   act that safe mode, or the reading of the runs a kill left open,
   forbids.
3. Ask the handler for its plan: what the act would change, and the mark
   of the state it read.
4. Check the mark the client passed back against that state.
5. Work out how much a yes takes. Make a challenge, or check the one the
   client confirmed and use it.
6. Make the change, saved with the request id and its result. An act
   that starts long work starts its task here, once its row is saved.
7. Outside the lock: the act's own last step, if it has one, then answer.

A refusal before the change saves nothing and is not remembered, so the
client may try again. A store's failure is returned for the link to treat
as a fault.
"""

import asyncio
import dataclasses
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, cast

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.long_work import Work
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
    StrongReason,
)

# The proofs a strong challenge takes. Only presence, until a signing key
# can be enrolled; the check of a signature comes with that.
_STRONG_ACCEPTS = ("presence",)

# The checks of `ActStore.save` for things that must hold. A plan that
# names a clash refuses with it when one of these fails.
_HOLD_CHECKS = frozenset(
    {
        "no_event_with_id",
        "no_message_waiting",
        "outbox_row_open",
        "job_not_running",
        "log_unchanged",
    }
)


@dataclass(frozen=True)
class Saved:
    """A change made in one transaction, and the act's result.

    `result` is the call's result record, built with `at_pos` 0, which the
    runner sets from the save. `clash` is the refusal to give when a thing the change
    says must hold no longer does.
    """

    change: ActChange
    result: object
    clash: Refusal | None = None


@dataclass(frozen=True)
class Written:
    """A change made outside the store, such as a file written whole.

    `write` makes it and gives the result record, a refusal, or a store's
    failure. The act is noted only after it, so a repeat after a kill runs
    `write` again, which must find its own end state and give it.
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
type ActHandler = Callable[[LinkContext, Any, str], Awaitable[Plan | Refusal | Failure]]

# A step after the save and outside the lock. It takes the params and the
# answer, and gives the answer the client gets.
type AfterSave = Callable[
    [LinkContext, Any, JsonObject], Awaitable[JsonObject | Refusal | Failure]
]


@dataclass(frozen=True)
class ActRow:
    """One act's row in a capability's table.

    `after_save` runs after the save, outside the lock, and gives the
    answer. `on_repeat` answers a repeat in place of the saved result.
    """

    handler: ActHandler
    after_save: AfterSave | None = None
    on_repeat: AfterSave | None = None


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
    `ids` makes the id of each piece of long work.
    """

    acts: ActStore
    challenges: Challenges
    clock: Clock
    safe: bool
    reading: Callable[[], bool]
    saved: Callable[[], None]
    lock: asyncio.Lock
    ids: IdSource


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

    async def run(
        self, call: str, params: object, client: str
    ) -> JsonObject | Refusal | Failure:
        """Run one act whose params passed the gates, and give its answer.

        `client` is the name the client gave in `link.hello`, which an act
        that saves an event names it by.
        """
        row = self._rows[call]
        asked = cast(_ActParams, params)
        args_hash = request_hash(call, owner_wire.to_wire(params))
        async with self._parts.lock:
            outcome = await self._under_lock(call, row, asked, client, args_hash)
        if isinstance(outcome, SavedAct):
            return await self._repeat(row, params, outcome, args_hash)
        if not isinstance(outcome, _Answered):
            return outcome
        if row.after_save is None:
            return outcome.answer
        after = await row.after_save(self._context, params, outcome.answer)
        if isinstance(after, Refusal | Failure):
            # The act is saved whatever its last step met.
            return dataclasses.replace(after, effect="done")
        return after

    async def _under_lock(
        self, call: str, row: ActRow, asked: _ActParams, client: str, args_hash: str
    ) -> "SavedAct | _Answered | Refusal | Failure":
        # The act saved under this request id before, or this act done now.
        found = await self._parts.acts.find(asked.request_id)
        if found is not None:
            return found
        return await self._first_time(call, row, asked, client, args_hash)

    async def _first_time(
        self, call: str, row: ActRow, asked: _ActParams, client: str, args_hash: str
    ) -> "_Answered | Refusal | Failure":
        refused = self._state_refusal(call)
        if refused is not None:
            return refused
        plan = await row.handler(self._context, asked, client)
        if not isinstance(plan, Plan):
            return plan
        if plan.shown is not None and plan.shown != plan.state:
            return refusal(
                "changed_since_shown", "It changed since you saw it. Look again."
            )
        proof = self._confirmed(call, asked.confirm, plan, args_hash)
        if isinstance(proof, Refusal):
            return proof
        act = _Unsaved(
            asked.request_id,
            call,
            args_hash,
            proof,
            plan.session_id,
            _asked_with(asked),
        )
        return await self._change(plan.way, act)

    def _state_refusal(self, call: str) -> Refusal | None:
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

    def _confirmed(
        self, call: str, confirm: Confirm | None, plan: Plan, args_hash: str
    ) -> SavedProof | None | Refusal:
        # The proof a yes was given with, None when no yes was needed, or
        # the refusal: a new challenge, or the confirmation's own refusal.
        level, why, lines = self._level(call, plan)
        if level == "none":
            return None
        challenges = self._parts.challenges
        if confirm is None:
            accepts = _STRONG_ACCEPTS if level == "strong" else ()
            ask = ChallengeAsk(level, why, plan.statement + lines, accepts)
            made = challenges.make(ask, call, args_hash, plan.state)
            return _needs_confirmation(made)
        challenge = challenges.check(confirm.challenge, args_hash, plan.state)
        if isinstance(challenge, Refusal):
            return challenge
        if challenge.level != level:
            # The state's mark held, but a fact the level reads moved, such
            # as the session reading outside text: ask again at the level
            # the act takes now, so a press never confirms a strong act.
            challenges.use(challenge.id)
            return refusal(
                "challenge_gone", "This now needs a different confirmation. Ask again."
            )
        proof = _proof_of(challenge, confirm)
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
    ) -> "_Answered | Refusal | Failure":
        acts = self._parts.acts
        match way:
            case Saved(change=change, result=result, clash=clash):
                saved = _without_pos(result)
                pos = await acts.save(act.saved({"result": saved}, self._now()), change)
                if isinstance(pos, Failure):
                    return _clash_or(pos, clash)
                self._changed()
                return _Answered({**saved, "at_pos": pos})
            case Written(write=write):
                result = await write()
                if isinstance(result, Refusal | Failure):
                    return result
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
                return told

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


def _proof_of(challenge: Challenge, confirm: Confirm) -> SavedProof | None | Refusal:
    # A press needs no proof: sending the confirmation is the press.
    if challenge.level != "strong":
        return None
    proof = confirm.proof
    if not isinstance(proof, PresenceProof) or proof.kind not in challenge.accepts:
        return refusal("proof_refused", "That proof is not one this service takes.")
    return SavedProof(kind="presence", by=proof.by)


def _asked_with(asked: _ActParams) -> JsonObject:
    # What the act was asked to do, as long work's row keeps it: without
    # the request id, which the act's own row keeps, and without the
    # confirmation, whose proof is the act's.
    wire = owner_wire.to_wire(asked)
    wire.pop("request_id", None)
    wire.pop("confirm", None)
    return wire


def _without_pos(result: object) -> dict[str, JsonValue]:
    # The result is saved without its place in the log: the first answer
    # takes it from the save, a repeat from the log as it is then.
    wire = owner_wire.to_wire(result)
    del wire["at_pos"]
    return wire


def _clash_or(failure: Failure, clash: Refusal | None) -> Refusal | Failure:
    check = failure.detail.get("check")
    if clash is not None and failure.kind == "conflict" and check in _HOLD_CHECKS:
        return clash
    return failure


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
