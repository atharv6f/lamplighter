"""A run asks you one thing and ends, and hands you what only you can finish."""

import asyncio
from collections.abc import Sequence
from dataclasses import replace

import pytest

from lamplighter.adapters import ScriptedReply, ScriptedTool, ScriptedTools
from lamplighter.core import RunSpec, asking_run_spec, job_run_spec, run_turn
from lamplighter.core.asking import (
    ASK_YOU,
    ASKED,
    HAND_OVER,
    Asked,
    HandedOver,
    asked_of,
    asked_text,
    handed_of,
    with_asking,
)
from lamplighter.core.asking_checks import (
    ASKS_LEAVE,
    FIRST_VERSION,
    JUMPING_SEARCH,
    NO_ADDRESS,
    NOT_A_GIVEN_ADDRESS,
    PRIVATE_SEARCH,
    SEARCH_FIRST,
    STILL_THEIRS,
    THEY_FINISH_IT,
    why_not_handed,
)
from lamplighter.core.asking_tools import (
    ASKED_NOTED,
    HANDED_NOTED,
    MOST_TURNED_BACK,
    NOT_ASKED,
)
from lamplighter.core.connect_app import CONNECT_APP
from lamplighter.core.harness_texts import ASKING_RULE, after_question, superseded
from lamplighter.ports import (
    Event,
    Failure,
    JsonObject,
    TextPart,
    ToolCallPart,
    ToolResult,
    ToolSpec,
)
from tests.loop_kit import Loop, in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, SPEC, inbound

CHAT = asking_run_spec(SPEC)
QUESTION = "Which Sam do you mean?"
ANSWERS = ["Sam Ortiz", "Sam Reyes"]
TEXT = "Which Sam do you mean?\n1. Sam Ortiz\n2. Sam Reyes"
PAY = "https://pay.example/bill/7"


def says(text: str) -> ScriptedReply:
    return ScriptedReply((TextPart(text),), "end")


def question(
    text: str = QUESTION,
    answers: Sequence[str] = ANSWERS,
    after_the_answer: str = "you_do_it",
    call_id: str = "q1",
) -> ToolCallPart:
    arguments: JsonObject = {
        "question": text,
        "answers": list(answers),
        "after_the_answer": after_the_answer,
    }
    return ToolCallPart(call_id, ASK_YOU, arguments)


def handed(call_id: str = "h1", **arguments: str) -> ToolCallPart:
    return ToolCallPart(call_id, HAND_OVER, {"what": "Pay the gas bill", **arguments})


def calls(*parts: ToolCallPart | TextPart) -> ScriptedReply:
    return ScriptedReply(parts, "tool_calls")


async def one_run(loop: Loop, spec: RunSpec, said: str) -> tuple[Event, ...]:
    accepted = await loop.inbox.accept(inbound("n1", said))
    assert not isinstance(accepted, Failure), accepted
    await run_turn(SESSION, spec, loop.deps)
    return await loop.events(SESSION)


def ran(
    *replies: ScriptedReply, said: str = "Write to Sam.", spec: RunSpec = CHAT
) -> tuple[Event, ...]:
    loop = in_memory(ModelByRequest(in_order(*replies)))
    return asyncio.run(one_run(loop, spec, said))


def payloads(events: Sequence[Event], kind: str) -> list[JsonObject]:
    return [event.payload for event in events if event.type == kind]


def results(events: Sequence[Event]) -> list[object]:
    return [each["text"] for each in payloads(events, "tool_result")]


# A question ends the run, and no model is asked again.


def test_a_question_ends_the_run_with_its_answers_numbered() -> None:
    events = ran(calls(TextPart("I found two."), question()))
    (reply,) = payloads(events, "reply_ready")
    assert str(reply["text"]).startswith(f"I found two.\n\n{TEXT}")
    (end,) = payloads(events, "run_end")
    assert (end["reason"], end["detail"]) == ("done", ASKED)
    assert results(events) == [ASKED_NOTED]


def test_a_run_that_asked_is_not_checked_and_not_sent_back() -> None:
    claim = TextPart("I've saved the plan to plan.md.")
    events = ran(calls(claim, question()))
    (verdict,) = payloads(events, "check_verdict")
    assert verdict["outcome"] == "unknown"
    assert "it asked you something" in str(verdict["evidence"])
    assert payloads(events, "reply_sent_back") == []


def test_the_calls_after_a_question_are_not_run() -> None:
    later = ToolCallPart("c2", "current_time", {})
    events = ran(calls(question(), later))
    assert results(events) == [ASKED_NOTED, after_question("current_time")]


def test_the_calls_before_a_question_are_run() -> None:
    first = ToolCallPart("c0", "wait", {"seconds": 0})
    assert results(ran(calls(first, question()))) == ["Waited 0 seconds.", ASKED_NOTED]


def test_a_message_that_waits_is_read_before_you_are_asked() -> None:
    async def scenario() -> tuple[Event, ...]:
        model = ModelByRequest(in_order(calls(waits, question()), says("To Ortiz.")))
        loop = in_memory(model, tools=ScriptedTools([ScriptedTool(slow, typed)]))
        told.append(loop)
        return await one_run(loop, CHAT, "Write to Sam.")

    async def typed(arguments: JsonObject) -> ToolResult:
        del arguments
        await told[0].inbox.accept(inbound("n2", "Ortiz, I mean."))
        return ToolResult("Looked.", False, "none")

    told: list[Loop] = []
    slow = ToolSpec("look", "Look.", {"type": "object", "properties": {}})
    waits = ToolCallPart("c0", "look", {})
    events = asyncio.run(scenario())
    assert results(events) == ["Looked.", superseded(ASK_YOU)]
    assert payloads(events, "run_end")[0]["detail"] == ""


# A question code can see is needless goes back, and is put in the end.


@pytest.mark.parametrize(
    ("asked", "said", "why"),
    [
        (question("Should I send it?", ["Yes", "No"]), "Tell Sam.", ASKS_LEAVE),
        (question("Is it ok to book?", ["Yes", "No"]), "Tell Sam.", ASKS_LEAVE),
        (
            question(after_the_answer="user_pays_signs_or_signs_in"),
            "Pay Sam.",
            THEY_FINISH_IT,
        ),
        (question("Which city?", ["Bath", "Leeds"]), "Buy tickets.", THEY_FINISH_IT),
        (question(), "Could you please, please sign it?", THEY_FINISH_IT),
        (question(), "Write a packing list for the trip in a file.", FIRST_VERSION),
        (question(), "Please make me a Notion page with a plan.", FIRST_VERSION),
        (question(), "Write to Sam Ortiz.", '"Sam Ortiz"'),
        (
            question("Which day?", ["Thursday 16 July 2027", "Later"]),
            "Move it.",
            "Thursday 16 July 2027 is a Friday",
        ),
        (question("Which day?", ["Monday", "Sunday"]), "Move it.", "Monday and Sunday"),
    ],
)
def test_a_needless_or_wrong_question_goes_back(
    asked: ToolCallPart, said: str, why: str
) -> None:
    events = ran(calls(asked), says("Done."), said=said)
    (result,) = payloads(events, "tool_result")
    assert why in str(result["text"]) and result["is_error"] is True
    assert result["refused"] is True
    assert payloads(events, "run_end")[0]["detail"] == ""


def test_another_fault_in_the_next_question_goes_back_too() -> None:
    leave = question("Should I send it?", ["Yes", "No"])
    wrong = question("Which day?", ["Monday", "Later"])
    events = ran(calls(leave), calls(replace(wrong, id="q2")), says("Fine."))
    assert ASKS_LEAVE in str(results(events)[0])
    assert "Monday is in nothing" in str(results(events)[1])


def test_a_question_told_of_one_fault_is_still_held_for_the_next() -> None:
    wrong = question("Which day?", ["Thursday 16 July 2027", "Later"])
    both = (calls(wrong), calls(replace(wrong, id="q2")), says("Fine."))
    events = ran(*both, said="Buy tickets.")
    assert THEY_FINISH_IT in str(results(events)[0])
    assert "Thursday 16 July 2027 is a Friday" in str(results(events)[1])


@pytest.mark.parametrize(
    ("said", "after"),
    [
        ("Buy two tickets for the zoo.", "you_do_it"),
        # Paying comes before a list that you could change.
        ("Write a list.", "user_pays_signs_or_signs_in"),
    ],
)
def test_a_question_about_what_you_finish_goes_back_twice_and_is_then_put(
    said: str, after: str
) -> None:
    three = tuple(
        calls(question(call_id=f"q{turn}", after_the_answer=after)) for turn in range(3)
    )
    first, second, third = results(ran(*three, said=said))
    assert THEY_FINISH_IT in str(first) and STILL_THEIRS in str(second)
    assert third == ASKED_NOTED


def test_a_question_with_every_fault_is_put_before_the_model_is_told_to_stop() -> None:
    wrong = question("Shall I get them for Monday?", ["Two adults", "No"])
    four = tuple(calls(replace(wrong, id=f"q{turn}")) for turn in range(4))
    events = ran(*four, said="Buy tickets for two adults.")
    *back, last = results(events)
    assert len(set(back)) == len(back) == MOST_TURNED_BACK
    assert last == ASKED_NOTED
    assert payloads(events, "run_end")[0]["detail"] == ASKED


def test_a_question_after_a_hand_over_is_about_something_else() -> None:
    said = f"Pay {PAY} and then tell Sam."
    first = calls(question("How many?"))
    after = calls(question("Which Sam should I tell?", call_id="q2"))
    events = ran(first, calls(handed(address=PAY)), after, said=said)
    told, *rest = results(events)
    assert THEY_FINISH_IT in str(told)
    assert rest == [HANDED_NOTED, ASKED_NOTED]


def test_the_same_question_sent_again_is_put() -> None:
    leave = question("Should I send it?", ["Yes", "No"])
    events = ran(calls(leave), calls(replace(leave, id="q2")))
    assert results(events)[1] == ASKED_NOTED
    assert payloads(events, "run_end")[0]["detail"] == ASKED


def with_a_web(*replies: ScriptedReply) -> tuple[Event, ...]:
    """Ask in a chat that can search a made-up web."""

    async def search(arguments: JsonObject) -> ToolResult:
        return ToolResult(f"Nothing for {arguments}.", False, "none")

    spec = ToolSpec("web_search", "Search.", {"type": "object", "properties": {}})
    web = ScriptedTools([ScriptedTool(spec, search)])
    loop = in_memory(ModelByRequest(in_order(*replies)), tools=web)
    return asyncio.run(one_run(loop, CHAT, "Watch that page."))


SEARCHED = ToolCallPart("s1", "web_search", {})


@pytest.mark.parametrize(
    "asked",
    [
        "Which page should I watch?",
        "Where is it? Best if you paste the link.",
        "Which ferry should I watch for a free place? (The port, and the page if you"
        " know it.)",
    ],
)
def test_a_question_for_a_page_goes_back_once_until_the_web_is_searched(
    asked: str,
) -> None:
    page = question(asked, ["The union's", "Another"])
    again = replace(page, id="q2")
    told = f"{NOT_ASKED} {SEARCH_FIRST}"
    assert results(with_a_web(calls(page), calls(again))) == [told, ASKED_NOTED]
    found = results(with_a_web(calls(SEARCHED), calls(page)))
    assert found[1:] == [ASKED_NOTED]
    # Nothing to search with, so nothing to tell.
    assert results(ran(calls(page))) == [ASKED_NOTED]


@pytest.mark.parametrize(
    ("asked", "said"),
    [
        (question(), "Write to Sam."),
        # You named both, so it is a real question.
        (question(), "Sam Ortiz or Sam Reyes, whoever is free."),
        (
            question(answers=["Sam Ortiz, the painter", "Sam Reyes"]),
            "Write to Sam Ortiz or Sam Reyes, whoever is free.",
        ),
        (question("Should I use the long one or the short one?"), "Print it."),
        (question("When should I send it?", ["Now", "Later"]), "Tell Sam."),
        # One word of an answer stands in your message by chance.
        (question("Say what?", ["Hello", "(your own message)"]), "Send a message."),
        (question(), "Tell Sam what we pay."),
        (question(), "Signal Sam."),
        (question(), "Write to Sam. The list is in the file."),
        # A first version of these would reach others, or can't be taken back.
        (question(), "Write a note to Sam."),
        (question(), "Draft a plan and email it to the team."),
        (question(), "Make a page on the shared wiki."),
        (question(), "Create a calendar event with Sam about the plan."),
        (question(), "Make the changes in the document Sam gave me."),
        (question(), "Make a payment for the page."),
        (question(), "Start deleting every old file in Downloads."),
    ],
)
def test_a_question_only_you_can_answer_is_put(asked: ToolCallPart, said: str) -> None:
    assert results(ran(calls(asked), said=said)) == [ASKED_NOTED]


# What only you can finish.


def test_what_you_must_finish_is_handed_over_and_the_run_goes_on() -> None:
    said = f"Pay {PAY} for me, and tell me the time."
    events = ran(calls(handed(address=PAY)), says("It's ready for you."), said=said)
    assert results(events) == [HANDED_NOTED]
    assert payloads(events, "run_end")[0]["detail"] == ""


def test_it_needs_an_address_or_a_search() -> None:
    events = ran(calls(handed()), says("Hm."), said=f"Pay {PAY}")
    assert NO_ADDRESS in str(results(events)[0])


def test_with_both_the_address_is_what_opens() -> None:
    both: JsonObject = {"what": "Pay", "address": PAY, "search": "gas bill"}
    assert handed_of(both) == HandedOver("Pay", address=PAY)
    call = handed(address=PAY, search="gas bill")
    events = ran(calls(call), says("It's ready for you."), said=f"Pay {PAY}")
    assert results(events) == [HANDED_NOTED]
    # An address nobody gave is still refused, whatever stands beside it.
    events = ran(calls(call), says("Hm."), said="Pay it.")
    assert NOT_A_GIVEN_ADDRESS in str(results(events)[0])


@pytest.mark.parametrize(
    ("address", "source", "given"),
    [
        (PAY, f"See {PAY}.", True),
        (PAY, "Pay at pay.example/bill/7 please", True),
        # Another path, and the start of a longer name.
        (f"{PAY}?to=me", f"See {PAY}.", False),
        ("https://pay.example/bill", "at pay.example/billing", False),
        ("https://pay.example", "at pay.example.evil.test", False),
        ("https://pay.example", "at notpay.example", False),
        ("https://pay.example", "me@pay.example", False),
        ("http://pay.example/bill/7", "http://pay.example/bill/7", False),
        # What comes before the `@` hides the real site.
        ("https://pay.example@evil.test", "https://pay.example@evil.test", False),
        ("https://pay.example/a b", "https://pay.example/a b", False),
        ("https://[bad", "https://[bad", False),
    ],
)
def test_only_an_address_that_was_given_gets_a_button(
    address: str, source: str, given: bool
) -> None:
    why = why_not_handed(HandedOver("Pay", address), (source,))
    assert why == (None if given else NOT_A_GIVEN_ADDRESS)


def test_an_address_nobody_gave_is_refused_each_time() -> None:
    twice = (calls(handed(address=PAY)), calls(handed("h2", address=PAY)))
    events = ran(*twice, says("I can't find the page."), said="Pay the gas bill.")
    assert all(NOT_A_GIVEN_ADDRESS in str(text) for text in results(events))
    assert len(results(events)) == 2


@pytest.mark.parametrize("words", ["\\ pay bill", "!w tea", "tea w!", "！ pay"])
def test_words_that_make_the_search_site_open_another_page_go_back(words: str) -> None:
    assert why_not_handed(HandedOver("Pay", None, words), ()) == JUMPING_SEARCH
    assert why_not_handed(HandedOver("Pay", None, "gas bill c#"), ()) is None


def test_an_address_from_a_file_gets_no_button() -> None:
    # A mail or a file that says "pay here" must not get one.
    async def read(arguments: JsonObject) -> ToolResult:
        del arguments
        return ToolResult(f"Pay at {PAY}", False, "none")

    tool = ToolSpec("notes", "Read.", {"type": "object", "properties": {}})
    tools = ScriptedTools([ScriptedTool(tool, read)])
    model = ModelByRequest(
        in_order(
            calls(ToolCallPart("c0", "notes", {})),
            calls(handed(address=PAY)),
            says("Search for it."),
        )
    )
    events = asyncio.run(one_run(in_memory(model, tools=tools), CHAT, "Pay it."))
    assert NOT_A_GIVEN_ADDRESS in str(results(events)[1])


def test_a_search_with_a_private_detail_is_refused() -> None:
    async def read(arguments: JsonObject) -> ToolResult:
        del arguments
        return ToolResult("Priya: priya.nair@example.com", False, "none")

    tool = ToolSpec("notes", "Read.", {"type": "object", "properties": {}})
    tools = ScriptedTools([ScriptedTool(tool, read)])
    model = ModelByRequest(
        in_order(
            calls(ToolCallPart("c0", "notes", {})),
            calls(handed(search="gas bill priya.nair@example.com")),
            calls(handed("h2", search="gas bill")),
            says("It's ready for you."),
        )
    )
    events = asyncio.run(one_run(in_memory(model, tools=tools), CHAT, "Pay it."))
    assert PRIVATE_SEARCH in str(results(events)[1])
    assert results(events)[2] == HANDED_NOTED


# Who has the tools.


def names_of(spec: RunSpec) -> set[str]:
    model = ModelByRequest(in_order(says("Hello.")))
    asyncio.run(one_run(in_memory(model), spec, "Hi."))
    return {tool.name for tool in model.requests[0].tools}


def test_only_a_run_you_talk_with_can_ask() -> None:
    assert names_of(CHAT) - names_of(SPEC) == {ASK_YOU, HAND_OVER, CONNECT_APP}
    assert job_run_spec(SPEC).asks_you is False
    assert not {ASK_YOU, HAND_OVER, CONNECT_APP} & names_of(
        replace(CHAT, kind="shadow")
    )


def test_its_front_has_the_rule_before_the_last_text_and_a_config_id_of_its_own() -> (
    None
):
    spec = replace(SPEC, system_texts=("Be brief.", "The facts."))
    chat = asking_run_spec(spec)
    assert chat.system_texts == ("Be brief.", ASKING_RULE, "The facts.")
    assert chat.config_id != spec.config_id
    assert chat.portable_config_id == spec.portable_config_id


def test_a_tool_of_the_same_name_is_refused() -> None:
    other = ToolSpec(ASK_YOU, "Another tool.", {"type": "object", "properties": {}})

    async def nothing(arguments: JsonObject) -> ToolResult:
        del arguments
        return ToolResult("", False, "none")

    with pytest.raises(ValueError, match="rename it"):
        with_asking(ScriptedTools([ScriptedTool(other, nothing)]).list_tools())


@pytest.mark.parametrize(
    "useless",
    [
        "I'll type it",
        "Somewhere else \u2014 I\u2019ll type it",
        "Let me paste the link",
        "Shows in a city I'll name",
        "Paste the page's address",
        "Paste the address",
        "Tell me the union's name and I'll find it",
    ],
)
def test_a_ready_answer_that_only_says_you_will_type_is_left_out(useless: str) -> None:
    call: JsonObject = {
        "question": "Which city is it?",
        "answers": ["Oakland", "I'll tell Rosa myself", useless],
        "after_the_answer": "you_do_it",
    }
    assert asked_of(call).answers == ("Oakland", "I'll tell Rosa myself")
    alone: JsonObject = {**call, "answers": [useless, useless]}
    assert asked_of(alone).answers == (useless, useless)


def test_the_question_as_text_numbers_its_answers() -> None:
    assert asked_text(Asked(QUESTION, tuple(ANSWERS), "you_do_it")) == TEXT
