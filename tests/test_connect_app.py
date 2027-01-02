"""A run asks you to connect an app: a chat's ends with it, and a job's goes on."""

import asyncio
from collections.abc import Sequence
from dataclasses import replace

import pytest

from lamplighter.adapters import ScriptedReply, ScriptedTool, ScriptedTools
from lamplighter.app.connector_offers import OFFERS
from lamplighter.core import (
    GrantedSet,
    RunSpec,
    asking_run_spec,
    connect_app,
    job_run_spec,
)
from lamplighter.core.accounts import Account
from lamplighter.core.asking import ASKED
from lamplighter.core.connect_app import (
    APP_TITLES,
    ASKED_IN_CHAT,
    CONNECT_APP,
    CONNECT_APP_SPEC,
    CONNECT_ENTRY,
    already_connected,
    asked_in_job,
    go_on_without,
    with_connect_app,
)
from lamplighter.core.harness_texts import after_question, superseded
from lamplighter.ports import (
    Event,
    JsonObject,
    TextPart,
    ToolCallPart,
    ToolResult,
    ToolSpec,
)
from tests.loop_kit import Loop, in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import SPEC, inbound
from tests.test_asking import calls, one_run, payloads, question, results, says
from tests.test_job_check_step import job_brief
from tests.test_job_ending import ends, run_of

CHAT = asking_run_spec(SPEC)
JOB = job_run_spec(SPEC)
WHY = "To read what the team said."
WORK = GrantedSet(
    "slack.read",
    "Read made-up messages.",
    ("slack__search",),
    Account("slack", "slack", "Slack", "Work"),
)


LOOK = ToolSpec("look", "Look.", {"type": "object", "properties": {}})


def needs(app: str = "slack", why: str = WHY, call_id: str = "a1") -> ToolCallPart:
    return ToolCallPart(call_id, CONNECT_APP, {"app": app, "why": why})


def in_a_chat(*replies: ScriptedReply, spec: RunSpec = CHAT) -> tuple[Event, ...]:
    loop = in_memory(ModelByRequest(in_order(*replies)))
    return asyncio.run(one_run(loop, spec, "What did the team say?"))


def in_a_job(*replies: ScriptedReply, spec: RunSpec = JOB) -> tuple[Event, ...]:
    loop = in_memory(ModelByRequest(in_order(*replies)))
    return asyncio.run(run_of(loop, spec, job_brief()))


def ending(events: Sequence[Event]) -> object:
    (end,) = payloads(events, "run_end")
    return end["reason"], end["detail"]


def test_the_words_a_model_reads_are_pinned() -> None:
    assert CONNECT_APP_SPEC.description == (
        "Ask the user to connect an app that the work needs and that you have no"
        " tools for. Use it only for these apps, and only when the answer or the"
        " change is in the user's own account there. They sign in themselves, and"
        " you get the app's tools after that. First do the part that needs no app."
    )
    assert ASKED_IN_CHAT == (
        "Asked. Your turn ends here, and you go on once it's connected."
    )
    assert connect_app.connected_text("Slack") == (
        "Slack is connected now. Go on with what I asked."
    )
    assert asked_in_job("Slack") == (
        "The user is asked to connect Slack, and the job runs again once they do."
        " Do the rest of the work now without Slack, and say in your reply what"
        " is missing."
    )
    assert already_connected("Slack") == (
        "Not asked. Slack is connected, and you have its tools. If the user wants"
        " to add another account of it, send the same call again."
    )
    assert go_on_without("Slack") == (
        "Not asked. The user said this job goes on without Slack. Do the rest of"
        " the work, and say in your reply what is missing."
    )


def test_a_run_can_ask_for_every_app_that_can_be_connected_and_no_other() -> None:
    offered = {offer.service: offer.title for offer in OFFERS}
    # No chat or job gets a tool of Google Drive's: only you put a copy there.
    assert offered.pop("drive") == "Google Drive"
    assert offered == APP_TITLES


def test_no_other_tool_has_the_name() -> None:
    with pytest.raises(ValueError, match=CONNECT_APP):
        with_connect_app((CONNECT_ENTRY,))


# In a chat the run ends with it.


def test_a_chat_ends_with_the_ask_and_says_where_to_connect_the_app() -> None:
    events = in_a_chat(calls(TextPart("Your notes say Monday."), needs()))
    assert results(events) == [ASKED_IN_CHAT]
    assert ending(events) == ("done", ASKED)
    (reply,) = payloads(events, "reply_ready")
    assert str(reply["text"]).startswith(
        f"Your notes say Monday.\n\nSlack isn't connected. {WHY}\n"
        "Connect it in Lamplighter on your Mac."
    )


def test_the_calls_after_the_ask_are_not_run() -> None:
    later = ToolCallPart("c2", "current_time", {})
    events = in_a_chat(calls(needs(), later))
    assert results(events) == [ASKED_IN_CHAT, after_question("current_time")]


def test_a_question_after_the_ask_is_not_put() -> None:
    events = in_a_chat(calls(needs(), question()))
    assert results(events)[0] == ASKED_IN_CHAT
    assert len(payloads(events, "tool_result")) == 2
    (reply,) = payloads(events, "reply_ready")
    assert str(reply["text"]).startswith("Slack isn't connected.")


def test_a_message_that_waits_is_read_before_the_app_is_asked_for() -> None:
    async def scenario() -> tuple[Event, ...]:
        looks = ToolCallPart("c0", "look", {})
        model = ModelByRequest(in_order(calls(looks, needs()), says("Left alone.")))
        loop = in_memory(model, tools=ScriptedTools([ScriptedTool(LOOK, typed)]))
        told.append(loop)
        return await one_run(loop, CHAT, "What did the team say?")

    async def typed(arguments: JsonObject) -> ToolResult:
        del arguments
        await told[0].inbox.accept(inbound("n2", "Never mind."))
        return ToolResult("Looked.", False, "none")

    told: list[Loop] = []
    events = asyncio.run(scenario())
    assert results(events) == ["Looked.", superseded(CONNECT_APP)]
    assert ending(events) == ("done", "")


@pytest.mark.parametrize(
    "arguments",
    [
        {"app": "outlook", "why": WHY},
        {"app": "drive", "why": WHY},
        {"app": "slack"},
        {"app": "slack", "why": ""},
    ],
)
def test_an_ask_that_does_not_fit_goes_back(arguments: JsonObject) -> None:
    wrong = ToolCallPart("a1", CONNECT_APP, arguments)
    events = in_a_chat(calls(wrong), says("I can't look there."))
    (result,) = payloads(events, "tool_result")
    assert result["is_error"] is True
    assert ending(events) == ("done", "")


def test_an_app_the_chat_has_is_asked_for_only_when_it_is_sent_again() -> None:
    spec = replace(CHAT, connector_sets=(WORK,))
    once = in_a_chat(calls(needs()), says("I'll look."), spec=spec)
    assert results(once) == [already_connected("Slack")]
    assert ending(once) == ("done", "")
    twice = in_a_chat(calls(needs()), calls(needs(call_id="a2")), spec=spec)
    assert results(twice) == [already_connected("Slack"), ASKED_IN_CHAT]
    # Another app is another ask, and is turned back by nothing.
    other = in_a_chat(calls(needs("github")), spec=spec)
    assert results(other) == [ASKED_IN_CHAT]


# A job's run goes on without it.


def test_a_job_asks_and_does_the_rest() -> None:
    events = in_a_job(
        calls(needs()), ends("done", "Notes read"), says("All but Slack.")
    )
    assert results(events)[0] == asked_in_job("Slack")
    (reply,) = payloads(events, "reply_ready")
    assert str(reply["text"]).startswith("All but Slack.")


def test_a_job_told_to_do_without_an_app_does_not_ask_for_it() -> None:
    spec = replace(JOB, go_without=("slack",))
    events = in_a_job(calls(needs()), ends(), says("All but Slack."), spec=spec)
    assert results(events)[0] == go_on_without("Slack")


def test_a_job_never_asks_for_a_second_account() -> None:
    spec = replace(JOB, connector_sets=(WORK,))
    asked = (calls(needs()), calls(needs(call_id="a2")))
    events = in_a_job(*asked, ends(), says("Read."), spec=spec)
    assert results(events)[:2] == [already_connected("Slack")] * 2


def test_a_job_s_run_has_the_tool_and_a_rehearsal_has_not() -> None:
    def offered(spec: RunSpec) -> set[str]:
        model = ModelByRequest(in_order(ends(), says("Done.")))
        asyncio.run(run_of(in_memory(model), spec, job_brief()))
        return {tool.name for tool in model.requests[0].tools}

    assert CONNECT_APP in offered(JOB)
    assert CONNECT_APP not in offered(replace(JOB, kind="shadow"))
    assert CONNECT_APP not in offered(SPEC)


def test_the_tool_s_words_are_in_the_config_of_a_chat_and_of_a_job(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = asking_run_spec(SPEC).config_id, job_run_spec(SPEC).config_id
    other = replace(CONNECT_APP_SPEC, description="Made up.")
    monkeypatch.setattr("lamplighter.core.asking.CONNECT_APP_SPEC", other)
    monkeypatch.setattr("lamplighter.core.job_ending.CONNECT_APP_SPEC", other)
    after = asking_run_spec(SPEC).config_id, job_run_spec(SPEC).config_id
    assert before[0] != after[0] and before[1] != after[1]
