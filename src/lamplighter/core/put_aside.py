"""A change that a job's run puts aside for you, and the run that puts it to you.

Nobody watches a job's run, so a change that needs your yes doesn't stop it:
the call isn't run, its result says so, and the run goes on to its reply. Once
the reply is out, a follow-up in the same session starts with the exact calls
that were put aside, written by code, so that no model forgets one or makes it
another way. There each is asked about as in any chat. Pure.
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace

from lamplighter.core.account_picks import SavedPick
from lamplighter.core.accounts import Account
from lamplighter.core.answered_calls import answered_calls
from lamplighter.core.event_types import TOOL_RESULT
from lamplighter.core.held_texts import ChangeKey, change_key, held_back
from lamplighter.core.job_run_before import JOB_TRIGGERS
from lamplighter.core.limits import MOST_CALLS_OF_A_REPLY
from lamplighter.core.reply import Reply
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import OpenCall, RunView, call_key
from lamplighter.ports import (
    USER_MESSAGE,
    Event,
    FollowUp,
    JsonObject,
    Message,
    StopEvent,
    ToolCallPart,
    Usage,
    from_stored,
    to_plain,
)

FOLLOW_UP = "follow_up"
# The details of a follow-up's end that isn't your stop: your message goes
# first, or a newer run of the job asks about the same.
YOUR_MESSAGE = "your_message"
NEWER_RUN = "newer_run"
# The ends after which you are asked again about what is left, the settings going
# out of use among them.
ASKED_AGAIN = (YOUR_MESSAGE, NEWER_RUN, "config_changed", "config_reverted")
# The answers after which a call of a follow-up was not done and you did not
# say no to it. One that ran on a late yes is answered again by its own result.
LEFT_UNDONE = ("not_run", "superseded", "late_yes")
# The same for a text written in the place of one that was held, where a refusal
# settles nothing either.
NOTHING_CAME_OF_IT = (*LEFT_UNDONE, "denied")


@dataclass(frozen=True, slots=True)
class PutAside:
    """A call that was put aside, as the model made it, and what it would touch.

    `target` is as the rules read it. `pick` is the account it goes to, for an
    app's tool.
    """

    name: str
    arguments: JsonObject
    target: str
    pick: SavedPick | None = None

    @property
    def key(self) -> tuple[str, str, str]:
        """What makes two of them the same change."""
        return call_key(ToolCallPart(id="", name=self.name, arguments=self.arguments))

    def takes_the_place_of(self, older: "PutAside") -> bool:
        """Say whether a card for this change makes the card for an older one stale.

        It does when both touch the same thing. A tool that names nothing it
        touches has its own name there, and then only the same call counts: two
        drafts to different people are both still yours to decide.
        """
        same_place = (self.name, self.target) == (older.name, older.target)
        return self.key == older.key or (same_place and self.target != self.name)


def puts_aside(view: RunView, spec: RunSpec) -> bool:
    """Say whether a call that needs your yes is put aside, and not asked about.

    That is each one of a job's own run, so that no run waits for you. A read is
    among them only where its server asks and others see it, since the policy lets
    any other run or refuses it. A rehearsal skips its changes, and a trial has code
    to answer.
    """
    return spec.for_job and spec.kind == "chat" and view.trigger in JOB_TRIGGERS


def is_of_a_job(view: RunView, spec: RunSpec) -> bool:
    """Say whether your yes to a job at its set-up holds for this run.

    It does for the job's own runs, for the one that asks about what such a run
    put aside, and for a rehearsal, which reads what the real run would. A run you
    start yourself in the job's session follows a chat's rules.
    """
    if spec.kind == "shadow":
        return True
    return spec.kind == "chat" and view.trigger in (*JOB_TRIGGERS, FOLLOW_UP)


def put_aside_of(call: OpenCall, target: str) -> JsonObject:
    """Give what the result of a call put aside keeps, for the follow-up."""
    if call.call.arguments is None:
        raise ValueError("a call whose arguments did not parse is never decided")
    kept = PutAside(call.call.name, call.call.arguments, target, call.pick)
    return {"put_aside": to_plain(kept)}


def follow_up_spec(spec: RunSpec) -> RunSpec:
    """Give the settings of a job's follow-up: the job's own, with you there.

    It isn't the job's run, so it doesn't say how the job went, and nothing it
    waits for is given up when the job's time to catch up ends.
    """
    return replace(spec, for_job=False, wake=None, hold_lapses_at=None)


def put_aside_at(events: Sequence[Event], seqs: Sequence[int]) -> dict[int, PutAside]:
    """Give the calls put aside at `seqs`, by seq, each different change once."""
    found: dict[int, PutAside] = {}
    known: set[tuple[str, str, str]] = set()
    for event in events:
        if event.seq not in seqs or event.type != TOOL_RESULT:
            continue
        one = from_stored(PutAside, event.payload["put_aside"])
        if one.key not in known:
            known.add(one.key)
            found[event.seq] = one
    return found


def asks_of(payload: JsonObject) -> tuple[int, ...]:
    """Give the seqs that a follow-up's first message names, none for another's."""
    saved = payload.get("follow_up")
    return () if saved is None else from_stored(FollowUp, saved).asks


def still_undone(events: Sequence[Event], run_id: str) -> dict[int, PutAside]:
    """Give what a follow-up was to put to you and has not dealt with, by seq.

    A call was dealt with when it ran, whatever came of it, or you said no, or
    nobody answered in time, or a rule refused it. A text that was held before it
    went out was dealt with only once one written in its place was.
    """
    run = [event for event in events if event.run_id == run_id]
    every = _asked_in(events, run)
    dealt = {
        change_key(call)
        for call in answered_calls(run)
        if call.harness not in LEFT_UNDONE
    }
    open_yet = _held_and_left(run, every.values())
    return {s: one for s, one in every.items() if one.key not in dealt - open_yet}


def not_told_of(events: Sequence[Event], run_id: str) -> dict[int, PutAside]:
    """Give what a follow-up was to put to you and ended without a word on, by seq.

    That is what it never came to, and a text that was held before it went out when
    its model wrote none in its place.
    """
    run = [event for event in events if event.run_id == run_id]
    every = _asked_in(events, run)
    answered = {change_key(call) for call in answered_calls(run)}
    told = answered - _held_and_left(run, every.values())
    return {seq: one for seq, one in every.items() if one.key not in told}


def _held_and_left(run: Sequence[Event], every: Iterable[PutAside]) -> set[ChangeKey]:
    # The texts that were held, with nothing in their place that was dealt with.
    return {
        key
        for key, instead in held_back(run, {one.key for one in every}).items()
        if all(each.harness in NOTHING_CAME_OF_IT for each in instead)
    }


def _asked_in(events: Sequence[Event], run: Sequence[Event]) -> dict[int, PutAside]:
    asks = [seq for e in run if e.type == USER_MESSAGE for seq in asks_of(e.payload)]
    return put_aside_at(events, asks)


@dataclass(frozen=True, slots=True)
class FirstReply:
    """A run's first reply, when code wrote it, and its calls' accounts, as saved."""

    reply: JsonObject
    picks: tuple[JsonObject, ...]


def first_reply(
    asks: Sequence[PutAside], accounts: Sequence[Account], new_id: Callable[[], str]
) -> FirstReply:
    """Give the reply that makes the calls again, as code and no model wrote it.

    It used no tokens and cost nothing. A reply holds so many calls at most, and
    those over it are left for the next follow-up. `accounts` are those the run
    has: the account of a call is shown under the name it has now.
    """
    calls: list[ToolCallPart] = []
    picks: list[JsonObject] = []
    for ask in asks[:MOST_CALLS_OF_A_REPLY]:
        call = ToolCallPart(id=new_id(), name=ask.name, arguments=ask.arguments)
        calls.append(call)
        if ask.pick is not None:
            pick = to_plain(_pick_now(ask.pick, accounts, call.id))
            assert isinstance(pick, dict)
            picks.append(pick)
    return FirstReply(saved_from_code(reply_by_code(calls)), tuple(picks))


def reply_by_code(calls: Sequence[ToolCallPart]) -> Reply:
    """Give the reply that makes these calls, which no model was asked for."""
    return Reply(
        message=Message(role="assistant", parts=tuple(calls)),
        usage=Usage(0, 0, 0, 0),
        end=StopEvent("tool_calls", "tool_calls", model_reported=None, skipped=0),
    )


def saved_from_code(reply: Reply) -> JsonObject:
    """Give the saved form of a reply that code wrote. It cost nothing."""
    plain = to_plain(reply)
    assert isinstance(plain, dict)
    free: JsonObject = {"cost_micro_dollars": 0, "cost_with_no_cache": 0}
    return {**plain, **free, "from_code": True}


def _pick_now(pick: SavedPick, accounts: Sequence[Account], call_id: str) -> SavedPick:
    # Since the call was put aside you may have named the account anew, or added
    # a second one of its app, which its question must then tell apart.
    pick = replace(pick, call_id=call_id, asked_as=call_id)
    now = next((each for each in accounts if each.id == pick.account), None)
    if now is None:
        return pick
    several = sum(each.service == now.service for each in accounts) > 1
    return replace(pick, name=now.name, address=now.address, several=several)


def is_from_code(reply: Event) -> bool:
    """Say whether code wrote a saved reply, so that no model was asked for it."""
    return reply.payload.get("from_code") is True
