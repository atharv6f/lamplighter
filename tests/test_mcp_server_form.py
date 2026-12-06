"""A connector server that asks you to confirm a call: its question, and your yes."""

from dataclasses import replace
from typing import Any

import httpx
import pytest

from lamplighter.ports import (
    Compensated,
    ConfirmRule,
    Failure,
    Plan,
    ServerQuestion,
    ToolResult,
    question_hash,
)
from tests.contract.test_compensator import DELETE
from tests.test_mcp_provider import (
    ADD,
    Built,
    NotesServer,
    broken,
    build,
    replied,
    run,
    server_record,
)

RULE = ConfirmRule(field="made_up_choice", yes="MADE_UP_ONCE")
MESSAGE = "The made-up notes server asks: may Lamplighter list your notes?"
QUESTION = ServerQuestion("notes", MESSAGE, "MADE_UP_ONCE", "Allow once")
HASH = question_hash(QUESTION)
CONTENT = {"made_up_choice": "MADE_UP_ONCE"}
ANSWER = {"made_up_choice": {"action": "accept", "content": CONTENT}}
LIST = {"limit": 2}


def schema(**field: Any) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {"made_up_choice": {"type": "string", **field}},
        "required": ["made_up_choice"],
    }


ENUM = schema(
    enum=["MADE_UP_ONCE", "MADE_UP_ALWAYS", "MADE_UP_NEVER"],
    enumNames=["Allow once", "Always allow", "Do not allow"],
)


def form(requested: dict[str, Any], message: str = MESSAGE) -> dict[str, Any]:
    params = {"mode": "form", "message": message, "requestedSchema": requested}
    return {"method": "elicitation/create", "params": params}


class Asking:
    """Answers each call of one tool with a form, until a call carries answers.

    `bodies` keeps every call it was sent, whole.
    """

    def __init__(self, requests: dict[str, Any], again: bool = False) -> None:
        self.requests = requests
        self.again = again
        self.bodies: list[dict[str, Any]] = []

    def __call__(self, body: dict[str, Any]) -> httpx.Response:
        self.bodies.append(body)
        params = body["params"]
        if "inputResponses" in params and not self.again:
            text = {"type": "text", "text": "Made-up notes."}
            return replied(body["id"], {"content": [text]})
        state = f"made-up-state-{len(self.bodies)}"
        asked = {"inputRequests": self.requests, "requestState": state}
        return replied(body["id"], {"resultType": "input_required", **asked})


def asking_built(asking: Asking, calls: int = 2) -> Built:
    built = build(record=replace(server_record(), confirm=RULE))
    built.server.answers["list_notes"] = [asking] * calls
    return built


def listed(
    built: Built, confirmed: str | None
) -> ToolResult | ServerQuestion | Failure:
    async def scenario(built: Built) -> ToolResult | ServerQuestion | Failure:
        return await built.provider.call("notes__list_notes", LIST, confirmed)

    return run(scenario, built)


def test_a_call_with_no_yes_gives_the_server_s_question_and_runs_nothing() -> None:
    asking = Asking({"made_up_choice": form(ENUM)})
    built = asking_built(asking)
    assert listed(built, None) == QUESTION
    assert len(asking.bodies) == 1


def test_a_yes_to_the_same_question_answers_it_once_with_its_state() -> None:
    asking = Asking({"made_up_choice": form(ENUM)})
    built = asking_built(asking)
    got = listed(built, HASH)
    assert got == ToolResult("Made-up notes.", is_error=False, effect="none")
    first, answered = asking.bodies
    assert answered["id"] != first["id"]
    assert answered["params"]["arguments"] == first["params"]["arguments"]
    assert answered["params"]["requestState"] == "made-up-state-1"
    assert answered["params"]["inputResponses"] == ANSWER


def test_a_change_its_server_asks_about_is_made_once_after_your_yes() -> None:
    asking = Asking({"made_up_choice": form(ENUM)})
    built = build(record=replace(server_record(), confirm=RULE))
    built.server.answers["create_note"] = [asking] * 3
    plan = Plan("t", None, None)

    async def scenario(built: Built) -> list[ToolResult | ServerQuestion | Failure]:
        provider = built.provider
        first = await provider.apply("notes__add_note", ADD, plan)
        second = await provider.apply("notes__add_note", ADD, plan, HASH)
        return [first, second]

    asked, made = run(scenario, built)
    assert asked == QUESTION
    assert isinstance(made, ToolResult) and made.effect == "done", made
    # The call with no yes was asked, and so was the first leg of the call
    # with it; your yes answered the second, once.
    assert ["inputResponses" in b["params"] for b in asking.bodies] == [
        False,
        False,
        True,
    ]


def test_your_yes_is_sent_with_the_token_renewed_for_the_call() -> None:
    server = NotesServer(token="made-up-token-2")
    built = build(
        server,
        ["made-up-token-1", "made-up-token-2"],
        replace(server_record(), confirm=RULE),
    )
    asking = Asking({"made_up_choice": form(ENUM)})
    server.answers["list_notes"] = [asking] * 2
    got = listed(built, HASH)
    assert got == ToolResult("Made-up notes.", is_error=False, effect="none")
    assert built.broker.calls == [("token", "notes"), ("renew", "notes")]
    assert len(asking.bodies) == 2


def test_a_yes_to_other_words_is_not_sent_and_the_new_question_is_given() -> None:
    changed = "The made-up notes server asks something else."
    asking = Asking({"made_up_choice": form(ENUM, changed)})
    built = asking_built(asking)
    assert listed(built, HASH) == replace(QUESTION, text=changed)
    assert len(asking.bodies) == 1


def test_a_server_that_asks_again_after_your_yes_is_not_answered_twice() -> None:
    asking = Asking({"made_up_choice": form(ENUM)}, again=True)
    built = asking_built(asking, calls=3)
    got = listed(built, HASH)
    assert isinstance(got, Failure), got
    assert (got.kind, got.effect) == ("needs_user", "none")
    assert len(asking.bodies) == 2


def test_an_answer_whose_connection_broke_is_never_sent_again() -> None:
    asking = Asking({"made_up_choice": form(ENUM)})
    built = build(record=replace(server_record(), confirm=RULE))
    built.server.answers["list_notes"] = [asking, broken, asking]
    got = listed(built, HASH)
    assert isinstance(got, Failure), got
    assert got.kind == "unavailable"
    assert len(asking.bodies) == 1 and len(built.server.calls) == 2


def test_a_choice_of_one_of_is_read_with_its_title() -> None:
    choices = [
        {"const": "MADE_UP_ONCE", "title": "Just this once"},
        {"const": "MADE_UP_NEVER", "title": "Never"},
    ]
    asking = Asking({"made_up_choice": form(schema(oneOf=choices))})
    built = asking_built(asking)
    assert listed(built, None) == replace(QUESTION, label="Just this once")


def test_a_choice_the_server_names_nothing_is_called_by_its_value() -> None:
    asking = Asking({"made_up_choice": form(schema(enum=["MADE_UP_ONCE"]))})
    built = asking_built(asking)
    assert listed(built, None) == replace(QUESTION, label="MADE_UP_ONCE")


TWO_REQUIRED = {**ENUM, "required": ["made_up_choice", "made_up_reason"]}
OPTIONAL_TOO = {
    **ENUM,
    "properties": {**ENUM["properties"], "made_up_reason": {"type": "string"}},
}
TITLE_NOT_A_TEXT = {**ENUM, "title": 7}
NO_YES = schema(enum=["MADE_UP_ALWAYS"])
FREE_TEXT = schema()
# Each of these would offer the yes but for the one thing wrong with it.
NOT_A_TEXT = schema(type="number", enum=["MADE_UP_ONCE"])
URL_MODE = form(ENUM)
URL_MODE["params"] = {**URL_MODE["params"], "mode": "url", "url": "https://x.invalid"}


@pytest.mark.parametrize(
    "requests",
    [
        {"made_up_choice": form(TWO_REQUIRED)},
        {"made_up_choice": form(OPTIONAL_TOO)},
        {"made_up_choice": form(TITLE_NOT_A_TEXT)},
        {"made_up_choice": form(NO_YES)},
        {"made_up_choice": form(FREE_TEXT)},
        {"made_up_choice": form(NOT_A_TEXT)},
        {"made_up_choice": URL_MODE},
        {"made_up_choice": form(ENUM), "made_up_other": form(ENUM)},
        {"made_up_choice": {"method": "sampling/createMessage", "params": {}}},
    ],
    ids=[
        "two_required",
        "optional_too",
        "title_not_a_text",
        "no_yes",
        "free_text",
        "not_a_text",
        "url_mode",
        "two_requests",
        "not_a_form",
    ],
)
def test_a_form_your_yes_cannot_answer_is_asked_for_nothing(
    requests: dict[str, Any],
) -> None:
    asking = Asking(requests)
    built = asking_built(asking)
    got = listed(built, HASH)
    assert isinstance(got, Failure), got
    assert (got.kind, got.effect) == ("needs_user", "none")
    assert "cannot give" in got.message
    assert len(asking.bodies) == 1


def test_a_server_whose_file_may_not_ask_is_never_read_for_a_question() -> None:
    asking = Asking({"made_up_choice": form(ENUM)})
    built = build()
    built.server.answers["list_notes"] = [asking]
    got = listed(built, HASH)
    assert isinstance(got, Failure), got
    assert got.kind == "needs_user"
    assert len(asking.bodies) == 1


def test_an_undo_that_meets_a_question_never_answers_it() -> None:
    # Your yes to the undo was not a yes to the server's words.
    asking = Asking({"made_up_choice": form(ENUM)})
    built = asking_built(asking)
    built.server.answers["delete_note"] = [asking]

    async def scenario(built: Built) -> Compensated | Failure:
        return await built.compensator.compensate(DELETE)

    got = run(scenario, built)
    assert isinstance(got, Failure), got
    assert len(asking.bodies) == 1


TITLED: dict[str, Any] = {
    **schema(
        enum=["MADE_UP_ONCE"],
        title="Made-up choice",
        description="Lets the made-up server list your notes once.",
    ),
    "title": "Made-up confirmation",
}


def test_every_word_of_the_form_is_in_the_question() -> None:
    asking = Asking({"made_up_choice": form(TITLED)})
    built = asking_built(asking)
    got = listed(built, None)
    assert isinstance(got, ServerQuestion), got
    assert got.text == (
        f"{MESSAGE}\nMade-up confirmation\nMade-up choice\n"
        "Lets the made-up server list your notes once."
    )


def test_a_yes_to_a_form_whose_other_words_changed_is_not_sent() -> None:
    # The message and the choice's name are the same, but the field now
    # says something else: your yes was not to these words.
    asking = Asking({"made_up_choice": form(TITLED)})
    built = asking_built(asking)
    first = listed(built, None)
    assert isinstance(first, ServerQuestion), first
    changed = {**TITLED["properties"]["made_up_choice"], "description": "Other."}
    asking.requests = {
        "made_up_choice": form({**TITLED, "properties": {"made_up_choice": changed}})
    }
    got = listed(built, question_hash(first))
    assert isinstance(got, ServerQuestion), got
    assert got.text.endswith("\nOther.")
    assert not any("inputResponses" in b["params"] for b in asking.bodies)


def test_a_change_whose_form_cannot_be_answered_did_not_happen() -> None:
    asking = Asking({"made_up_choice": form(TWO_REQUIRED)})
    built = build(record=replace(server_record(), confirm=RULE))
    built.server.answers["create_note"] = [asking]

    async def scenario(built: Built) -> ToolResult | ServerQuestion | Failure:
        return await built.provider.apply("notes__add_note", ADD, Plan("t", None, None))

    got = run(scenario, built)
    assert isinstance(got, Failure), got
    assert (got.kind, got.effect) == ("needs_user", "none")


def test_the_answer_gets_only_what_is_left_of_the_call_s_time() -> None:
    # The file gives no timeout, so the default of 120 seconds holds for
    # the whole call, both of its sends.
    asking = Asking({"made_up_choice": form(ENUM)})
    built = asking_built(asking)

    def slow(body: dict[str, Any]) -> httpx.Response:
        built.clock.seconds += 120
        return asking(body)

    built.server.answers["list_notes"] = [slow, asking]
    got = listed(built, HASH)
    assert isinstance(got, Failure), got
    assert (got.kind, got.effect) == ("timeout", "none")
    assert len(asking.bodies) == 1


def test_a_read_that_may_ask_is_sent_again_once_when_its_stream_broke() -> None:
    asking = Asking({"made_up_choice": form(ENUM)})
    built = asking_built(asking)
    built.server.answers["list_notes"] = [broken, asking, asking]
    got = listed(built, HASH)
    assert got == ToolResult("Made-up notes.", is_error=False, effect="none")
    assert len(built.server.calls) == 3
    assert ["inputResponses" in b["params"] for b in asking.bodies] == [False, True]
