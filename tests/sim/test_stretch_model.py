"""The stand-in's replies: each step of a request's turn, the same on a retry."""

import dataclasses
import json
from collections.abc import Sequence

import pytest

from lamplighter.adapters import ScriptedBreak, ScriptedReply
from lamplighter.core.job_runs import Repair, job_inbound, repair_inbound
from lamplighter.core.look_ending import END_LOOK_SPEC
from lamplighter.ports import (
    ArrivedMail,
    CameBefore,
    Message,
    ModelRequest,
    TextPart,
    ToolCallPart,
    ToolResultPart,
    job_json,
)
from tests.sim.stretch import (
    Call,
    Stretch,
    StretchCheck,
    Turn,
    draw_stretch,
    mail_id,
    scheduled,
)
from tests.sim.stretch_model import UNPLANNED, Choose, choose_for
from tests.test_job_runs import row_of

NOTE = Call("call-1", "note", {"n": 1}, "none")
PUT = Call("call-2", "put", {"name": "file-2", "text": "Made-up text 2."}, "yes")
BOOK = Call("call-3", "book", {"slot": "slot-3"}, "no")
MESSAGE_TURN = Turn("m1", ((NOTE, PUT), (BOOK,)), "[m1] A made-up answer.")
JOB_TURN = Turn("job-1", ((PUT,),), "[job-1] A made-up answer.")
STRETCH = Stretch(
    seed=1,
    days=2,
    zone="Pacific/Auckland",
    terminal_chats=False,
    messages=(),
    jobs=(),
    turns=(MESSAGE_TURN, JOB_TURN),
    barrier=(),
)
# A job run's message and a repair's, as the service makes them, with the
# made-up brief swapped for a tagged one.
_ROW = row_of('check = "made-up-check"')
_BRIEF = "Read my made-up notes."
JOB_RUN = job_inbound(_ROW, None).text.replace(_BRIEF, "[job-1] Do the made-up job.")
REPAIR = repair_inbound(_ROW, Repair(1, 9)).text.replace(
    _BRIEF, "[job-1] Do the made-up job."
)
# The row is due at 07:30 UTC on 26 November, 21:15 in its zone,
# Pacific/Chatham.
DUE = "202611262115"


def _request(said: str, *steps: Sequence[str]) -> ModelRequest:
    # The run's message, then for each step a reply of those calls and a
    # message of their results.
    messages = [Message("user", (TextPart(text=said),))]
    for step in steps:
        messages.append(
            Message(
                "assistant",
                tuple(
                    ToolCallPart(id=call_id, name="note", arguments={})
                    for call_id in step
                ),
            )
        )
        messages.append(
            Message(
                "user",
                tuple(
                    ToolResultPart(call_id=call_id, text="Done.", is_error=False)
                    for call_id in step
                ),
            )
        )
    return ModelRequest(
        system=("Made-up system text.",),
        messages=tuple(messages),
        tools=(),
        max_output=1000,
        cache_hints=(),
        deadline_ms=60_000,
        retries=0,
    )


def _calls(reply: ScriptedReply | ScriptedBreak) -> list[ToolCallPart]:
    assert isinstance(reply, ScriptedReply) and reply.reason == "tool_calls"
    return [part for part in reply.parts if isinstance(part, ToolCallPart)]


def _text(reply: ScriptedReply | ScriptedBreak) -> str:
    assert isinstance(reply, ScriptedReply) and reply.reason == "end"
    [part] = reply.parts
    assert isinstance(part, TextPart)
    return part.text


def test_a_message_s_turn_is_played_step_by_step_then_its_text() -> None:
    choose = choose_for(STRETCH)
    said = "[m1] A made-up message."
    first = _calls(choose(_request(said)))
    assert [(c.id, c.name, c.arguments) for c in first] == [
        ("call-1", "note", {"n": 1}),
        ("call-2", "put", {"name": "file-2", "text": "Made-up text 2."}),
    ]
    second = _calls(choose(_request(said, ["call-1", "call-2"])))
    assert [c.id for c in second] == ["call-3"]
    last = choose(_request(said, ["call-1", "call-2"], ["call-3"]))
    assert _text(last) == "[m1] A made-up answer."


def test_a_request_asked_again_gets_the_same_reply() -> None:
    # As after a kill: the first step's request, the next one's, then the
    # first one's again.
    choose = choose_for(STRETCH)
    first = _request("[m1] A made-up message.")
    asked = choose(first)
    assert choose(_request("[m1] A made-up message.", ["call-1", "call-2"])) != asked
    assert choose(first) == asked


def test_each_job_run_s_calls_are_its_own_by_due_time_and_attempt() -> None:
    choose = choose_for(STRETCH)
    [run] = _calls(choose(_request(JOB_RUN)))
    assert (run.id, run.arguments) == (
        f"call-2-{DUE}0",
        {"name": f"file-2-{DUE}0", "text": f"Made-up text 2.-{DUE}0"},
    )
    next_day = JOB_RUN.replace("2026-11-26 21:15", "2026-11-27 21:15")
    assert next_day != JOB_RUN
    [later] = _calls(choose(_request(next_day)))
    assert later.id == "call-2-2026112721150"
    [repair] = _calls(choose(_request(REPAIR)))
    assert repair.id == f"call-2-{DUE}1"


def test_an_integer_argument_stays_an_integer() -> None:
    turn = Turn("job-1", ((NOTE,),), "[job-1] A made-up answer.")
    stretch = Stretch(1, 2, "Pacific/Auckland", False, (), (), (turn,), ())
    [call] = _calls(choose_for(stretch)(_request(JOB_RUN)))
    assert call.arguments == {"n": int(f"1{DUE}0")}


def test_the_latest_tagged_message_picks_the_turn() -> None:
    # A later message in the same session starts its own turn.
    request = _request("[job-1] Then this.")
    earlier = Message("user", (TextPart(text="[m1] First this."),))
    reply = Message("assistant", (TextPart(text="[m1] A made-up answer."),))
    request = ModelRequest(
        system=request.system,
        messages=(earlier, reply, *request.messages),
        tools=(),
        max_output=1000,
        cache_hints=(),
        deadline_ms=60_000,
        retries=0,
    )
    assert _calls(choose_for(STRETCH)(request))[0].id == "call-2"


def test_a_message_of_yours_with_no_tag_gets_done() -> None:
    # As a wrong code typed for a question, after a tagged message.
    request = _request("[m1] A made-up message.", ["call-1", "call-2"])
    untagged = Message("user", (TextPart(text="Untagged made-up text."),))
    reply = Message("assistant", (TextPart(text="[m1] A made-up answer."),))
    request = ModelRequest(
        system=request.system,
        messages=(*request.messages, reply, untagged),
        tools=(),
        max_output=1000,
        cache_hints=(),
        deadline_ms=60_000,
        retries=0,
    )
    assert _text(choose_for(STRETCH)(request)) == UNPLANNED


def test_a_note_of_the_harness_is_not_a_message_of_yours() -> None:
    # A note of a stopped run joins your side after the tagged message, and
    # its turn goes on.
    request = _request("[m1] A made-up message.", ["call-1", "call-2"])
    last = request.messages[-1]
    note = TextPart(text="Note from the harness, not from the user: made up.")
    request = ModelRequest(
        system=request.system,
        messages=(*request.messages[:-1], Message("user", (*last.parts, note))),
        tools=(),
        max_output=1000,
        cache_hints=(),
        deadline_ms=60_000,
        retries=0,
    )
    assert [call.id for call in _calls(choose_for(STRETCH)(request))] == ["call-3"]


def test_a_request_with_no_message_of_yours_is_a_mistake() -> None:
    note = Message("user", (TextPart(text="Note from the harness: made up."),))
    request = _request("[m1] Unused.")
    request = ModelRequest(
        system=request.system,
        messages=(note,),
        tools=(),
        max_output=1000,
        cache_hints=(),
        deadline_ms=60_000,
        retries=0,
    )
    with pytest.raises(AssertionError, match="run's message"):
        choose_for(STRETCH)(request)


def _played(choose: Choose, said: str) -> list[ToolCallPart]:
    # Every call of the turn, step by step, to its text.
    made: list[list[str]] = []
    every: list[ToolCallPart] = []
    while True:
        reply = choose(_request(said, *made))
        if isinstance(reply, ScriptedReply) and reply.reason == "end":
            return every
        step = _calls(reply)
        every += step
        made.append([call.id for call in step])


def test_no_two_calls_of_a_drawn_stretch_s_runs_share_an_id_or_a_change() -> None:
    other_day = JOB_RUN.replace("2026-11-26 21:15", "2026-11-27 21:15")
    for seed in range(100):
        stretch = draw_stretch(seed)
        choose = choose_for(stretch)
        said = [m.text for m in stretch.messages if m.kind in ("say", "answer_older")]
        for job in stretch.jobs:
            tagged = f"[{job.job_id}] Do the made-up job."
            said += [
                run.replace("[job-1] Do the made-up job.", tagged)
                for run in (JOB_RUN, other_day, REPAIR)
            ]
        made = [call for text in said for call in _played(choose, text)]
        assert len({call.id for call in made}) == len(made), seed
        changes = {(c.name, json.dumps(c.arguments, sort_keys=True)) for c in made}
        assert len(changes) == len(made), seed


def test_a_request_the_model_s_api_would_refuse_is_a_mistake() -> None:
    request = _request("[m1] A made-up message.", ["call-1"])
    wrong = ModelRequest(
        system=request.system,
        messages=request.messages[:-1],
        tools=(),
        max_output=1000,
        cache_hints=(),
        deadline_ms=60_000,
        retries=0,
    )
    with pytest.raises(AssertionError, match="last message is the user's"):
        choose_for(STRETCH)(wrong)


def test_of_messages_joined_into_one_the_last_one_s_turn_is_played() -> None:
    joined = Message(
        "user",
        (TextPart(text="[job-1] A made-up message."), TextPart(text="[m1] Then this.")),
    )
    request = _request("[m1] Unused.")
    request = ModelRequest(
        system=request.system,
        messages=(joined,),
        tools=(),
        max_output=1000,
        cache_hints=(),
        deadline_ms=60_000,
        retries=0,
    )
    assert [call.id for call in _calls(choose_for(STRETCH)(request))] == [
        "call-1",
        "call-2",
    ]


def test_a_reply_s_tag_does_not_start_a_turn() -> None:
    # A reply's text begins with a tag too. Taken for a message, it would
    # play that turn again from its first step.
    request = _request("[m1] A made-up message.")
    reply = Message(
        "assistant",
        (
            TextPart(text="[job-1] A made-up answer."),
            ToolCallPart(id="call-1", name="note", arguments={}),
        ),
    )
    results = Message(
        "user", (ToolResultPart(call_id="call-1", text="Done.", is_error=False),)
    )
    request = ModelRequest(
        system=request.system,
        messages=(*request.messages, reply, results),
        tools=(),
        max_output=1000,
        cache_hints=(),
        deadline_ms=60_000,
        retries=0,
    )
    assert [call.id for call in _calls(choose_for(STRETCH)(request))] == ["call-3"]


def test_a_look_finds_what_is_in_the_messages_it_was_given() -> None:
    check = StretchCheck((60.0, 120.0, 180.0), (1, 2, 1))
    stretch = dataclasses.replace(STRETCH, check=check)
    (watched,) = scheduled(stretch)
    row = dataclasses.replace(
        _ROW,
        job_json=job_json(watched),
        mail=(ArrivedMail("gmail", (mail_id(1),), 0),),
    )
    # What it was told already names a message of an earlier look.
    before = CameBefore(told=f"- Made-up news {mail_id(0)}0", said="", outside=True)
    said = job_inbound(row, None, before).text
    asked = dataclasses.replace(_request(said), tools=(END_LOOK_SPEC,))
    (call,) = _calls(choose_for(stretch)(asked))
    found = call.arguments and call.arguments["findings"]
    assert isinstance(found, list)
    names = [each["headline"] for each in found if isinstance(each, dict)]
    assert names == ["Made-up news mail-1-0", "Made-up news mail-1-1"]
    assert ["question" in each for each in found if isinstance(each, dict)] == [
        False,
        True,
    ]
    after = _request(said, [call.id])
    ended = choose_for(stretch)(dataclasses.replace(after, tools=(END_LOOK_SPEC,)))
    assert _text(ended) == "Done."
