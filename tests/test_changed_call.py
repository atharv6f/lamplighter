"""You change a call before your yes: your version runs, once, and both are kept."""

import asyncio
import json
from collections.abc import Sequence
from dataclasses import replace

import pytest

from lamplighter.adapters import FakeProofs, ScriptedReply, made_up_signature
from lamplighter.core import ProofsNow, Waiting, run_turn
from lamplighter.core.answered_calls import answered_calls
from lamplighter.core.changed_call import (
    CHANGED_BY_YOU,
    MayChange,
    OtherAccount,
    changed_hash,
    form_of,
    read_may_change,
    your_version,
)
from lamplighter.core.link import Outside, new_fold, step_in_full, timeline_of
from lamplighter.core.next_move import SaveAnswer, UseUp
from lamplighter.core.policy import Rule
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.signed_texts import question_text
from lamplighter.ports import (
    ChangedCall,
    Event,
    Failure,
    Inbound,
    InboxEntry,
    JsonObject,
    SavedProof,
    ToolCallPart,
    utc_text,
)
from lamplighter.ports import owner_records as records
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import (
    ASK_PUT,
    DONE,
    Scene,
    acted,
    asks,
    of_type,
    put,
    results,
    scene_of,
    typed,
    with_rules,
)
from tests.run_history import AT, SESSION
from tests.test_account_step import BOTH, HOME, LEE, OPEN, WORK, TwoMailboxes, spec_of
from tests.test_account_step import asks as through_one
from tests.test_button_answers import needing_code
from tests.test_mac_answers import KEY_ID, PUBLIC_KEY, from_mac, lane_move
from tests.test_mac_answers import saved as saved_answer
from tests.test_request_moves import UNTIL

ASKS_PUT = with_rules(ASK_PUT)
TEXTS: JsonObject = {
    "type": "object",
    "properties": {"to": {"type": "string"}, "size": {"type": "integer", "maximum": 5}},
}


def pressed(
    scene_asked: JsonObject, at: str, *changes: ChangedCall, native_id: str = "p1"
) -> Inbound:
    """Your yes from the app, with what you changed first."""
    return replace(
        typed(native_id, "", at),
        channel="mac",
        kind="approval_answer",
        approval_id=str(scene_asked["approval_id"]),
        answer="yes",
        changes=changes,
    )


def asked_then_yes(
    scene: Scene, *changes: ChangedCall, spec: RunSpec = ASKS_PUT
) -> tuple[Event, ...]:
    """Play the scene to its question, and say yes with these changes."""

    async def body(scene: Scene) -> None:
        await scene.say(typed("m1", "Change them.", AT))
        assert isinstance(await scene.turn(spec), Waiting)
        [asked] = of_type(await scene.events(), "approval_asked")
        at = utc_text(scene.loop.clock.now())
        await scene.say(pressed(asked.payload, at, *changes))
        await scene.turn(spec)

    return acted(scene, body)


def ran(events: Sequence[Event]) -> list[object]:
    return [event.payload.get("ran") for event in of_type(events, "tool_intent")]


def test_your_version_runs_and_the_model_s_is_kept_beside_it() -> None:
    scene = scene_of(asks(put("a", "one")))
    events = asked_then_yes(scene, ChangedCall(0, {"text": "two"}))
    assert scene.world.texts == {"a": "two"}
    # The reply still holds the call as the model wrote it.
    reply = of_type(events, "model_response")[0]
    assert '"one"' in json.dumps(reply.payload) and "two" not in str(reply.payload)
    assert ran(events) == [{"name": "put", "arguments": {"name": "a", "text": "two"}}]
    [answered] = of_type(events, "approval_answered")
    assert answered.payload["changes"] == [
        {
            "call_index": 0,
            "arguments": {"text": "two"},
            "account": None,
            "left_out": False,
        }
    ]
    [effect] = scene.rows.values()
    assert effect.action.args == {"name": "a", "text": "two"}


def test_the_model_is_told_what_you_wrote() -> None:
    scene = scene_of(asks(put("a", "one")))
    events = asked_then_yes(scene, ChangedCall(0, {"text": "two"}))
    [result] = results(events)
    assert result[CHANGED_BY_YOU] == {"arguments": {"text": "two"}}
    # It stands beside the result's own text, which other code reads.
    assert "two" not in str(result["text"])
    model = scene.loop.model
    assert isinstance(model, ModelByRequest)
    told = str(model.requests[-1].messages[-1])
    assert "The person changed this call before saying yes." in told
    assert '{"arguments": {"text": "two"}}' in told


def test_a_yes_with_no_change_is_saved_as_before() -> None:
    events = asked_then_yes(scene_of(asks(put("a", "one"))))
    [answered] = of_type(events, "approval_answered")
    assert "changes" not in answered.payload
    assert ran(events) == [None]
    assert CHANGED_BY_YOU not in results(events)[0]


def test_one_of_several_changes_may_be_changed() -> None:
    scene = scene_of(asks(put("a", "1"), put("b", "2", "c2")))
    events = asked_then_yes(scene, ChangedCall(1, {"text": "3"}))
    assert scene.world.texts == {"a": "1", "b": "3"}
    assert [CHANGED_BY_YOU in each for each in results(events)] == [False, True]


def test_one_left_out_is_a_no_to_it_and_a_yes_to_the_rest() -> None:
    scene = scene_of(asks(put("a", "1"), put("b", "2", "c2"), put("c", "3", "c3")))
    events = asked_then_yes(scene, ChangedCall(1, {}, left_out=True))
    assert scene.world.texts == {"a": "1", "c": "3"}
    left_out = {result["call_id"]: result for result in results(events)}["c2"]
    assert left_out["harness"] == "declined"


def test_a_yes_is_bound_to_what_is_left_out() -> None:
    shown, left_out = "a" * 64, ChangedCall(1, {}, left_out=True)
    assert changed_hash(shown, (left_out,)) not in (
        changed_hash(shown, ()),
        changed_hash(shown, (ChangedCall(1, {}),)),
        changed_hash(shown, (ChangedCall(0, {}, left_out=True),)),
    )


def test_the_rules_are_asked_again_about_your_version() -> None:
    # Your version goes to a place no change may touch.
    spec = replace(ASKS_PUT, protected=("/work/locked",), work_dir="/work")
    scene = scene_of(asks(put("a", "one")))
    events = asked_then_yes(scene, ChangedCall(0, {"name": "locked"}), spec=spec)
    assert scene.world.texts == {}
    [result] = results(events)
    assert (result["harness"], result["rule_id"]) == ("denied", "protected_path")


def test_changes_that_do_not_fit_run_nothing() -> None:
    # The link refuses these before they are saved. A row written by hand is
    # still never run.
    scene = scene_of(asks(put("a", "one")))
    events = asked_then_yes(scene, ChangedCall(0, {"text": 3}))
    assert scene.world.texts == {}
    assert results(events)[0]["harness"] == "denied"


def test_what_has_a_form_of_its_own_is_not_changed_on_its_question() -> None:
    for kind in ("standing", "checked_first"):
        scene = scene_of(asks(put("a", "one")))
        getattr(scene.tools, kind).add("put")
        events = acted(scene, _only_asks)
        # A standing call is refused here for its marks, and one that is asked
        # about says nothing of how it may be changed.
        asked = of_type(events, "approval_asked")
        assert all("may_change" not in each.payload for each in asked)


async def _only_asks(scene: Scene) -> None:
    await scene.say(typed("m1", "Change them.", AT))
    await scene.turn(ASKS_PUT)


@pytest.mark.parametrize(
    ("value", "form"),
    [
        ("a", "text"),
        (["a", "b"], "lines"),
        ([], "lines"),
        (3, "number"),
        (1.5, "number"),
        (True, "yes_no"),
        ({"a": 1}, None),
        ([1], None),
        (None, None),
    ],
)
def test_the_form_a_new_value_is_written_in(value: object, form: str | None) -> None:
    assert form_of(value) == form  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "change",
    [
        ChangedCall(0, {"size": 9}),
        ChangedCall(0, {"to": 4}),
        ChangedCall(0, {"cc": "lee"}),
        ChangedCall(0, {}, "gmail3"),
    ],
    ids=["over the most", "another kind", "not in the call", "no such account"],
)
def test_a_version_the_tool_would_not_take_is_none(change: ChangedCall) -> None:
    call = ToolCallPart("c1", "gmail__draft", {"to": "jo", "size": 1})
    may = MayChange(TEXTS, (OtherAccount("gmail2", "Gmail", "Work", None),))
    assert isinstance(your_version(call, may, change), str)
    assert isinstance(your_version(call, None, ChangedCall(0, {"to": "lee"})), str)
    fits = your_version(call, may, ChangedCall(0, {"to": "lee"}, "gmail2"))
    assert fits == ToolCallPart("c1", "gmail2__draft", {"to": "lee", "size": 1})


def test_the_hash_of_your_version_is_of_all_you_changed_in_any_order() -> None:
    one, two = ChangedCall(0, {"text": "x"}), ChangedCall(1, {}, "gmail2")
    assert changed_hash("a" * 64, ()) == "a" * 64
    both = changed_hash("a" * 64, (one, two))
    assert both == changed_hash("a" * 64, (two, one))
    others = [
        changed_hash("b" * 64, (one, two)),
        changed_hash("a" * 64, (one,)),
        changed_hash("a" * 64, (one, replace(two, account="gmail3"))),
        changed_hash("a" * 64, (replace(one, arguments={"text": "y"}), two)),
    ]
    assert len({both, *others}) == 5


def test_a_signature_over_the_question_as_asked_is_no_yes_to_your_version() -> None:
    history = needing_code()
    enrolled = ProofsNow(
        anchored=True, keys={KEY_ID: PUBLIC_KEY}, check=FakeProofs(PUBLIC_KEY)
    )
    change = ChangedCall(0, {"what": "kite"})

    def yes(shown: str) -> tuple[InboxEntry, SavedProof, object]:
        text = question_text("ap-1", shown, UNTIL)
        proof = SavedProof(
            kind="signature",
            key=KEY_ID,
            signature=made_up_signature(PUBLIC_KEY, text),
            signed_text=text,
        )
        row = from_mac("yes", proof)
        row = replace(row, inbound=replace(row.inbound, changes=(change,)))
        return row, proof, lane_move(history, row, proofs=enrolled)

    row, _, move = yes("a" * 64)
    assert move == UseUp(row, "ap-1", "no_proof")
    row, proof, move = yes(changed_hash("a" * 64, (change,)))
    assert isinstance(move, SaveAnswer) and move == saved_answer(history, row, proof)


ASK_DRAFTS = Rule("ask_drafts", "ask", action_class="compensable")
DRAFT_TO: JsonObject = {"to": LEE}


def in_two_mailboxes(
    tools: TwoMailboxes, *changes: ChangedCall, later: RunSpec | None = None
) -> tuple[Event, ...]:
    """Ask to save a draft in Personal, and say yes with these changes."""
    spec = replace(BOTH, rules=(ASK_DRAFTS, *BOTH.rules))
    calls = (OPEN, through_one("draft", DRAFT_TO))
    replies = [ScriptedReply((part,), "tool_calls") for part in calls]
    loop = in_memory(ModelByRequest(in_order(*replies, DONE, DONE)), tools=tools)

    async def play() -> tuple[Event, ...]:
        assert not isinstance(
            await loop.inbox.accept(typed("m1", f"Write to {LEE}.", AT)), Failure
        )
        assert isinstance(await run_turn(SESSION, spec, loop.deps), Waiting)
        [asked] = of_type(await loop.events(SESSION), "approval_asked")
        at = utc_text(loop.clock.now())
        assert not isinstance(
            await loop.inbox.accept(pressed(asked.payload, at, *changes)), Failure
        )
        again = later or spec
        await run_turn(SESSION, again, loop.deps)
        return await loop.events(SESSION)

    return asyncio.run(play())


def test_you_may_move_a_change_to_another_account_of_the_app() -> None:
    tools = TwoMailboxes()
    events = in_two_mailboxes(tools, ChangedCall(0, {}, "gmail2"))
    [asked] = of_type(events, "approval_asked")
    may = read_may_change(asked.payload["may_change"])
    assert may is not None
    assert may.accounts == (OtherAccount("gmail2", "Gmail", "Work", WORK.address),)
    assert tools.done == [("gmail2__draft", DRAFT_TO)]
    assert results(events)[-1][CHANGED_BY_YOU] == {"arguments": {}, "account": "Work"}
    # From here on the chat's last change is known to be in that account.
    assert [call.name for call in answered_calls(events)][-1] == "gmail2__draft"


def test_the_step_says_what_ran() -> None:
    events = in_two_mailboxes(TwoMailboxes(), ChangedCall(0, {}, "gmail2"))
    timeline = timeline_of(new_fold(SESSION, Outside()), events)
    steps = [item for item in timeline.items if isinstance(item, records.StepItem)]
    assert (steps[-1].tool, steps[-1].changed) == ("gmail2__draft", True)
    [question] = [i for i in timeline.items if isinstance(i, records.Question)]
    assert (question.tool, question.changed) == ("gmail__draft", True)


def test_a_step_in_full_has_your_version_and_the_model_s() -> None:
    mine = "mira@fenwick.example"
    whole = in_full(ChangedCall(0, {"to": mine}, None))
    assert [(a.value.text, a.value.source) for a in whole.arguments] == [(mine, "you")]
    assert whole.asked_arguments is not None
    asked = [(each.value.text, each.value.source) for each in whole.asked_arguments]
    assert asked == [(LEE, "model")]
    moved = in_full(ChangedCall(0, {}, "gmail2"))
    assert [each.value.source for each in moved.arguments] == ["model"]


def in_full(change: ChangedCall) -> records.RunStepReturns:
    """Give the draft's step in full, after a yes with this change."""
    events = in_two_mailboxes(TwoMailboxes(), change)
    items = timeline_of(new_fold(SESSION, Outside()), events).items
    step = [item for item in items if isinstance(item, records.StepItem)][-1]
    return step_in_full(step, events, frozenset(), events[-1].seq)


def test_an_account_gone_since_the_question_gets_nothing() -> None:
    tools = TwoMailboxes()
    gone = replace(spec_of(HOME), rules=(ASK_DRAFTS, *BOTH.rules))
    events = in_two_mailboxes(tools, ChangedCall(0, {}, "gmail2"), later=gone)
    assert tools.done == []
    assert "can't be used now" in str(results(events)[-1]["text"])
