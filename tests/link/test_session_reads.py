"""`session.get`, `session.timeline` and `session.waiting` over a made-up log."""

import asyncio
from collections.abc import Coroutine
from typing import Any

import pytest

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.app.link import LinkContext
from lamplighter.app.link.sessions import session_get, session_timeline, session_waiting
from lamplighter.core.event_types import TOOL_INTENT, TOOL_RESULT
from lamplighter.ports import (
    Event,
    Failure,
    Inbound,
    Sender,
    ToolCallPart,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import PAGE, Refusal
from tests.link.feeds import save_made
from tests.link.made_events import SESSION, Log, at
from tests.link.test_notices import context_of

READ = ToolCallPart(id="call-1", name="read_file", arguments={"path": "notes.txt"})
EDIT = ToolCallPart(id="call-1", name="edit_file", arguments={"path": "notes.txt"})


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


def saved(*events: Event) -> LinkContext:
    log = InMemoryEventLog({}, 200_000)
    run(save_made(log, *events))
    return context_of(log)


def timeline(
    context: LinkContext, **asked: Any
) -> records.SessionTimelineReturns | Refusal | Failure:
    params = records.SessionTimelineParams(
        session=asked.pop("session", SESSION), **asked
    )
    return run(session_timeline(context, params))


def page(context: LinkContext, **asked: Any) -> records.SessionTimelineReturns:
    found = timeline(context, **asked)
    assert isinstance(found, records.SessionTimelineReturns), found
    return found


def refused(found: object) -> str:
    assert isinstance(found, Refusal), found
    return found.reason


def messages(count: int) -> list[Event]:
    # A session with `count` messages: one item each, in order.
    log = Log()
    return [
        log.started(),
        *(log.message(f"Made-up message {n}.") for n in range(count)),
    ]


def texts(found: records.SessionTimelineReturns) -> list[str]:
    return [
        item.text.text for item in found.items if isinstance(item, records.MessageItem)
    ]


def waiting_row(conversation: str) -> Inbound:
    return Inbound(
        channel="telegram",
        native_id="n1",
        conversation=conversation,
        sender=Sender(id="owner", verified=True),
        kind="message",
        text="Plan my week.",
        sent_at="2026-12-01T09:00:00.000Z",
        received_at="2026-12-01T09:00:00.000Z",
    )


def test_each_item_is_given_once_where_it_was_first_made_as_it_now_is() -> None:
    log = Log()
    events = [log.started(), log.message("Read my notes."), log.run()]
    events += [log.asked_model(), log.replied(READ)]
    events += [
        log.in_run(TOOL_INTENT, _intent(READ, "read")),
        log.in_run(
            TOOL_RESULT, {"call_id": READ.id, "text": "Notes.", "is_error": False}
        ),
    ]
    found = page(saved(*events))
    message, step = found.items
    assert isinstance(message, records.MessageItem)
    assert isinstance(step, records.StepItem)
    # The step was made by its intent and ended by its result: one item.
    assert (step.state, step.ended_at) == ("done", at(7))
    assert [each.id for each in found.runs] == ["run-1"]
    assert (found.earlier, found.at_pos) == (None, 7)


def test_the_newest_page_comes_first_and_earlier_walks_back() -> None:
    context = saved(*messages(5))
    newest = page(context, limit=2)
    assert (texts(newest), newest.earlier) == (
        ["Made-up message 3.", "Made-up message 4."],
        "3",
    )
    middle = page(context, limit=2, before=newest.earlier)
    assert (texts(middle), middle.earlier) == (
        ["Made-up message 1.", "Made-up message 2."],
        "1",
    )
    first = page(context, limit=2, before=middle.earlier)
    assert (texts(first), first.earlier) == (["Made-up message 0."], None)


def test_a_page_asked_around_an_item_holds_it_in_its_middle() -> None:
    context = saved(*messages(7))
    items = page(context).items
    middle = page(context, limit=3, around=items[3].id)
    assert texts(middle) == [f"Made-up message {n}." for n in (2, 3, 4)]
    assert middle.earlier == "2"
    # Near an end the page moves in, so it stays full.
    start = page(context, limit=3, around=items[0].id)
    assert (texts(start), start.earlier) == (
        [f"Made-up message {n}." for n in (0, 1, 2)],
        None,
    )
    end = page(context, limit=3, around=items[6].id)
    assert texts(end) == [f"Made-up message {n}." for n in (4, 5, 6)]


def test_a_limit_over_the_page_is_cut_to_it() -> None:
    found = page(saved(*messages(PAGE + 1)), limit=PAGE + 1)
    assert (len(found.items), found.earlier) == (PAGE, "1")


def test_an_open_question_is_sent_with_the_proofs_it_takes_now() -> None:
    log = Log()
    events = [log.started(), log.run(), log.asked_model()]
    reply = log.replied(EDIT)
    events += [reply, log.question(reply.seq, code_reason="cannot_undo")]
    found = page(saved(*events))
    [question] = [item for item in found.items if isinstance(item, records.Question)]
    assert question.accepts == ("presence", "code")


@pytest.mark.parametrize(
    ("asked", "reason"),
    [
        ({"session": "u" * 64}, "no_such"),
        ({"session": "Not an id!"}, "no_such"),
        ({"around": "no such item"}, "no_such"),
        ({"before": "1", "around": "an item"}, "bad_request"),
        ({"before": "-1"}, "bad_request"),
        ({"before": "1" * 20}, "bad_request"),
        ({"limit": 0}, "bad_request"),
    ],
)
def test_a_timeline_that_cannot_be_given_is_refused(
    asked: dict[str, Any], reason: str
) -> None:
    assert refused(timeline(saved(*messages(2)), **asked)) == reason


def test_a_session_whose_first_message_waits_has_an_empty_timeline() -> None:
    context = saved()
    run(context.inbox.accept(waiting_row(SESSION)))
    found = page(context)
    assert (found.items, found.runs, found.earlier) == ((), (), None)


def test_a_session_is_given_as_it_is_now() -> None:
    context = saved(*messages(1))
    found = run(session_get(context, records.SessionGetParams(session=SESSION)))
    assert isinstance(found, records.SessionGetReturns), found
    assert (found.session.id, found.session.state, found.at_pos) == (SESSION, "idle", 2)


@pytest.mark.parametrize("session", ["u" * 64, "Not an id!"])
def test_a_session_neither_begun_nor_waiting_is_no_such(session: str) -> None:
    context = saved(*messages(1))
    found = run(session_get(context, records.SessionGetParams(session=session)))
    assert refused(found) == "no_such"


def test_a_session_whose_message_waits_is_made_from_the_message() -> None:
    context = saved()
    run(context.inbox.accept(waiting_row(SESSION)))
    found = run(session_get(context, records.SessionGetParams(session=SESSION)))
    assert isinstance(found, records.SessionGetReturns), found
    assert found.session.first_words is not None
    assert found.session.first_words.text == "Plan my week."


def test_every_waiting_message_is_given_with_its_session() -> None:
    context = saved(*messages(1))
    run(context.inbox.accept(waiting_row("w" * 64)))
    found = run(session_waiting(context, records.SessionWaitingParams()))
    assert isinstance(found, records.SessionWaitingReturns), found
    [waiting] = found.messages
    assert (waiting.session.id, waiting.message.text.text) == (
        "w" * 64,
        "Plan my week.",
    )
    assert found.at_pos == 2


def _intent(call: ToolCallPart, action_class: str) -> dict[str, Any]:
    return {
        "call_id": call.id,
        "name": call.name,
        "action_class": action_class,
        "outward": False,
        "seen_by_others": False,
        "decision": "allow",
        "rule_id": "allow_reads",
    }
