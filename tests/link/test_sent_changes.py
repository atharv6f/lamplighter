"""`sent.list` and `sent.get`: what left this Mac, and who said yes to it."""

import dataclasses
from collections.abc import Sequence

import pytest

from lamplighter.adapters.in_memory import (
    InMemoryBlobStore,
    InMemoryEffectLedger,
    InMemoryEventLog,
)
from lamplighter.app.link import LinkContext, OwnParts
from lamplighter.app.link.feed import Feed
from lamplighter.app.link.run_record_parts import RunRecordParts
from lamplighter.app.link.sent_changes import sent_get, sent_list
from lamplighter.core.event_types import APPROVAL_ANSWERED, TOOL_INTENT
from lamplighter.core.link import Outside
from lamplighter.ports import (
    Action,
    EffectResult,
    Event,
    Failure,
    ToolCallPart,
    effect_key,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_link import Refusal
from tests.link.feeds import save_made
from tests.link.made_events import SESSION, Log
from tests.link.test_notices import context_of
from tests.link.test_session_reads import run
from tests.waiting_clock import JumpingClock

EVENT = ToolCallPart(
    id="call-1", name="calendar__add_event", arguments={"summary": "Lunch"}
)
EMAIL = ToolCallPart(
    id="call-1",
    name="gmail2__send_email",
    arguments={"to": ["mira@example.com", "lee@example.com"], "subject": "Thursday"},
)
UNDO: JsonObject = {
    "kind": "compensate",
    "v": 1,
    "server": "calendar",
    "tool": "delete",
    "arguments": {"id": "e-1"},
}
DONE = EffectResult(outcome="done", output={"text": "Made-up."})


class Made:
    """A session whose run makes changes, and the ledger that holds them."""

    def __init__(self) -> None:
        self.log = Log()
        self.ledger = InMemoryEffectLedger(JumpingClock(), 200_000)
        self.events: list[Event] = [self.log.started(), self.log.run()]

    def change(self, call: ToolCallPart, asked: str = "", **intent: JsonValue) -> int:
        """Make one change. `asked` is the kind of proof its yes came with."""
        self.events.append(self.log.asked_model())
        reply = self.log.replied(call)
        self.events.append(reply)
        if asked:
            self._asked_and_said_yes(reply.seq, asked)
            intent["approval_id"] = "q1"
        action = Action(
            session_id=SESSION,
            reply_seq=reply.seq,
            call_index=0,
            attempt=0,
            tool=call.name,
            args=call.arguments or {},
            action_class="compensable",
            target=call.name,
            effect_key=effect_key(SESSION, reply.seq, 0, 0),
            action_hash="a" * 64,
            outward=True,
            seen_by_others=False,
        )
        begun = run(self.ledger.begin(action, None, UNDO))
        assert not isinstance(begun, Failure), begun
        payload: JsonObject = {
            "call_id": call.id,
            "name": call.name,
            "action_class": "compensable",
            "outward": True,
            "rule_id": "made_up",
            "effect_id": begun.effect.effect_id,
        }
        self.events.append(self.log.in_run(TOOL_INTENT, {**payload, **intent}))
        run(self.ledger.finish(begun.effect.effect_id, DONE))
        return begun.effect.effect_id

    def _asked_and_said_yes(self, reply_seq: int, proof: str) -> None:
        self.events.append(self.log.question(reply_seq, code_reason="others_see"))
        answered: dict[str, JsonValue] = {
            "approval_id": "q1",
            "answer": "yes",
            "answered_by": "you",
            "unexpected": False,
        }
        if proof == "signature":
            answered["proof"] = {
                "kind": "signature",
                "key": "made-up-key",
                "signed_text": "made up",
                "signature": "made-up",
            }
        self.events.append(self.log.in_run(APPROVAL_ANSWERED, answered))

    def context(self, outside: Outside | None = None) -> LinkContext:
        store = InMemoryEventLog({}, 200_000)
        run(save_made(store, *self.events))
        parts = RunRecordParts(self.ledger, InMemoryBlobStore(1), None, frozenset())
        context = context_of(store)
        if outside is not None:

            async def looked_up(session_id: str, own: Sequence[Event]) -> Outside:
                return outside

            feed = Feed(dataclasses.replace(context.feed.parts, outside=looked_up), 0)
            context = dataclasses.replace(context, feed=feed)
        return dataclasses.replace(context, own=OwnParts([parts]))


def _listed(
    context: LinkContext, cursor: str | None = None, limit: int | None = None
) -> records.SentListReturns:
    params = records.SentListParams(cursor=cursor, limit=limit)
    found = run(sent_list(context, params))
    assert isinstance(found, records.SentListReturns), found
    return found


def test_a_change_nobody_was_asked_about_says_so_and_can_go_back() -> None:
    made = Made()
    effect = made.change(EVENT)
    [row] = _listed(made.context()).changes
    assert (row.effect, row.session, row.tool) == (effect, SESSION, EVENT.name)
    assert (row.account, row.yes, row.can_undo) == ("calendar", "not_asked", True)
    assert row.about is not None and row.about.text == "Lunch"
    assert row.to is None and row.asked_at is None and row.changed is False


@pytest.mark.parametrize(("proof", "yes"), [("signature", "touch"), ("press", "press")])
def test_a_change_you_said_yes_to_says_how(proof: str, yes: str) -> None:
    made = Made()
    made.change(EMAIL, asked=proof)
    [row] = _listed(made.context()).changes
    assert (row.account, row.yes) == ("gmail2", yes)
    assert row.to is not None and row.to.text == "mira@example.com, lee@example.com"
    assert row.asked_at is not None and row.yes_at is not None


def test_a_change_you_wrote_yourself_says_so() -> None:
    made = Made()
    ran: JsonObject = {"name": EVENT.name, "arguments": {"summary": "Lunch"}}
    made.change(EVENT, asked="press", ran=ran)
    [row] = _listed(made.context()).changes
    assert row.changed is True
    assert row.about is not None and row.about.text == "Lunch"


def test_a_change_put_back_stays_and_cannot_go_back_twice() -> None:
    made = Made()
    first, second = made.change(EVENT), made.change(EVENT)
    run(made.ledger.mark_undone(first, second))
    row = _listed(made.context()).changes[1]
    assert (row.state, row.can_undo) == ("undone", False)
    assert row.undone_at is not None


def test_pages_go_on_where_the_one_before_ended() -> None:
    made = Made()
    effects = [made.change(EVENT) for _ in range(3)]
    context = made.context()
    first = _listed(context, limit=2)
    assert [row.effect for row in first.changes] == [effects[2], effects[1]]
    second = _listed(context, cursor=first.next, limit=2)
    assert [row.effect for row in second.changes] == [effects[0]]
    assert second.next is None


def test_a_job_is_named_and_its_rehearsal_sent_nothing() -> None:
    made = Made()
    made.change(EVENT)
    job = records.JobName(job="news", kept_here=False, rehearsal=False)
    [row] = _listed(made.context(Outside(job=job))).changes
    assert row.job == job
    rehearsal = Outside(job=dataclasses.replace(job, rehearsal=True))
    assert _listed(made.context(rehearsal)).changes == ()


def test_one_change_is_given_by_its_row_and_any_other_is_refused() -> None:
    made = Made()
    effect = made.change(EVENT)
    context = made.context()
    found = run(sent_get(context, records.SentGetParams(effect=effect)))
    assert isinstance(found, records.SentGetReturns)
    assert found.change == _listed(context).changes[0]
    missing = run(sent_get(context, records.SentGetParams(effect=99)))
    assert isinstance(missing, Refusal) and missing.reason == "no_such"
