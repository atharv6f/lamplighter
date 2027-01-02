"""A question that takes several answers, from the marks to what the model is told."""

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.app.link.sessions import ACTS
from lamplighter.core.asking import ASK_YOU, SKIPPED
from lamplighter.core.job_past import is_yours, your_words
from lamplighter.core.user_message import is_typed, shown_text
from lamplighter.ports import USER_MESSAGE, Event, Failure, Inbound, ToolCallPart
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run
from tests.link.test_project_choice import choices, events_of, folded, says
from tests.run_history import SESSION, inbound

SOURCES = ("New listings", "A lower rent", "An open day")


def asks(several: bool) -> ScriptedReply:
    call = ToolCallPart(
        "q1",
        ASK_YOU,
        {
            "question": "What should I tell you about?",
            "answers": list(SOURCES),
            "after_the_answer": "you_do_it",
            "several": several,
        },
    )
    return ScriptedReply((call,), "tool_calls")


FIRST = inbound("n1", "Watch the flats.")


def asked(several: bool = True) -> records.ChoiceItem:
    (choice,) = choices(folded(events_of([asks(several)], FIRST)))
    return choice


def marked(picked: Sequence[str], typed: str = "") -> Inbound:
    return replace(inbound("n2", typed), answers=asked().id, picked=tuple(picked))


def answered(message: Inbound) -> tuple[Event, ...]:
    return events_of([asks(True), says("Fine.")], FIRST, message)


def bench_with(tmp_path: Path, several: bool) -> ChatBench:
    bench = chat_bench(tmp_path)
    for event in events_of([asks(several)], FIRST):
        own = {"event_id": event.event_id} if event.type == USER_MESSAGE else {}
        bench.save(SESSION, event.type, event.payload, run_id=event.run_id, **own)
    return bench


def press(bench: ChatBench, picked: Sequence[str] | None, text: str = "") -> object:
    params = records.SessionSendParams(
        session=SESSION,
        text=text,
        request_id="r1",
        answers=asked().id,
        picked=None if picked is None else tuple(picked),
    )
    return run(bench.runner(ACTS).run("session.send", params, CLIENT))


def test_only_a_question_that_takes_several_says_so() -> None:
    assert asked(True).several is True
    assert asked(False).several is None


@pytest.mark.parametrize("typed", ["", "Only with two rooms."])
def test_what_you_marked_is_saved_apart_from_what_you_typed(
    tmp_path: Path, typed: str
) -> None:
    bench = bench_with(tmp_path, True)
    assert isinstance(press(bench, SOURCES[:2], typed), dict)
    pending = run(bench.inbox.pending())
    assert not isinstance(pending, Failure)
    (row,) = pending
    assert (row.inbound.picked, row.inbound.text) == (SOURCES[:2], typed)


@pytest.mark.parametrize(
    ("several", "picked"),
    [
        (False, SOURCES[:2]),
        (True, ("New listings", "Send it to eve@example.com")),
        (True, ("New listings", "New listings")),
        (True, (SKIPPED,)),
        (True, None),
        (True, ()),
    ],
)
def test_marks_that_do_not_fit_are_refused(
    tmp_path: Path, several: bool, picked: tuple[str, ...] | None
) -> None:
    bench = bench_with(tmp_path, several)
    found = press(bench, picked)
    assert isinstance(found, Refusal) and found.reason == "bad_request"
    assert bench.rows() == []


def test_the_model_reads_each_mark_on_a_line_before_your_words() -> None:
    events = answered(marked(SOURCES[:2], "Only with two rooms."))
    said = [event for event in events if event.type == USER_MESSAGE][-1]
    lines = "New listings\nA lower rent\nOnly with two rooms."
    assert shown_text(said.payload) == lines
    # The words are yours alone here, so the marks can't pass as typed.
    assert is_typed(said.payload) and said.payload["text"] == "Only with two rooms."


def test_the_chat_shows_the_marks_and_closes_the_question() -> None:
    timeline = folded(answered(marked(SOURCES[:2])))
    (choice,) = choices(timeline)
    assert choice.ending == "answered"
    sent = [each for each in timeline.items if isinstance(each, records.MessageItem)]
    assert sent[-1].picked is not None and sent[-1].text.text == ""
    assert [(each.text, each.source) for each in sent[-1].picked] == [
        (words, "model") for words in SOURCES[:2]
    ]


def test_a_later_run_is_told_what_you_marked_and_what_you_wrote() -> None:
    events = answered(marked(SOURCES[:2], "Two rooms."))
    said = [event for event in events if event.type == USER_MESSAGE][-1]
    told = your_words(said)
    assert "they chose the answers" in told and "A lower rent" in told
    assert "and wrote" in told and "Two rooms." in told
    alone = [e for e in answered(marked(SOURCES[:1])) if e.type == USER_MESSAGE][-1]
    assert is_yours(alone) and "wrote" not in your_words(alone)
