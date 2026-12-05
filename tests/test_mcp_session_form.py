"""The MCP session's capabilities, and a server's form asked and answered once."""

from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.mcp.server_link import ServerLink
from lamplighter.adapters.mcp_session import InputAsked, McpSession
from lamplighter.adapters.mcp_stdio import StdioTransport
from lamplighter.adapters.mcp_wire import META_CAPABILITIES, SessionFailure
from lamplighter.ports import ConfirmRule
from tests.fake_clock import FakeClock
from tests.mcp_test_server import FORM
from tests.test_mcp_session import Served, run, serving, text_of

FORMS: dict[str, Any] = {"elicitation": {"form": {}}}
ANSWER: dict[str, Any] = {
    "made_up_choice": {
        "action": "accept",
        "content": {"made_up_choice": "MADE_UP_ONCE"},
    }
}
RULE = ConfirmRule(field="made_up_choice", yes="MADE_UP_ONCE")


def _capabilities_sent(served: Served) -> dict[str, list[object]]:
    # The capabilities each request sent, by its method.
    sent: dict[str, list[object]] = {}
    for each in served.read():
        if "id" in each and "method" in each:
            meta = each["params"].get("_meta", {})
            sent.setdefault(each["method"], []).append(meta.get(META_CAPABILITIES))
    return sent


def _calls(served: Served) -> list[dict[str, Any]]:
    return [each for each in served.read() if each.get("method") == "tools/call"]


def test_a_session_built_with_capabilities_sends_them_on_every_request(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path)

    async def scenario() -> None:
        session = await served.opened(capabilities=FORMS)
        await session.list_tools(5)
        await session.call_tool("echo", {}, 5)
        await session.close()

    run(scenario)
    assert _capabilities_sent(served) == {
        "server/discover": [FORMS],
        "tools/list": [FORMS] * 3,
        "tools/call": [FORMS],
    }


def test_a_session_built_without_capabilities_sends_none(tmp_path: Path) -> None:
    served = serving(tmp_path)

    async def scenario() -> None:
        session = await served.opened()
        await session.list_tools(5)
        await session.call_tool("echo", {}, 5)
        await session.close()

    run(scenario)
    sent = _capabilities_sent(served)
    assert all(each == {} for listed in sent.values() for each in listed), sent


def test_asking_gives_what_the_server_asks_for_and_its_state(tmp_path: Path) -> None:
    served = serving(tmp_path, "--form")

    async def scenario() -> dict[str, Any] | InputAsked | SessionFailure:
        session = await served.opened(capabilities=FORMS)
        got = await session.ask_tool("echo", {"a": 1}, 5)
        await session.close()
        return got

    assert run(scenario) == InputAsked({"made_up_choice": FORM}, "made-up-state-1")
    assert len(_calls(served)) == 1


def test_a_plain_call_that_meets_a_form_is_input_required(tmp_path: Path) -> None:
    served = serving(tmp_path, "--form")

    async def scenario() -> dict[str, Any] | SessionFailure:
        session = await served.opened(capabilities=FORMS)
        got = await session.call_tool("echo", {}, 5)
        await session.close()
        return got

    got = run(scenario)
    assert isinstance(got, SessionFailure) and got.kind == "input_required"
    assert len(_calls(served)) == 1


@pytest.mark.parametrize("flag", ["--form-as-list", "--form-state-number"])
def test_a_plain_call_that_meets_a_form_it_cannot_read_is_input_required(
    tmp_path: Path, flag: str
) -> None:
    # As before any form could be asked: a plain call never reads the form.
    served = serving(tmp_path, "--form", flag)

    async def scenario() -> dict[str, Any] | SessionFailure:
        session = await served.opened(capabilities=FORMS)
        got = await session.call_tool("echo", {}, 5)
        await session.close()
        return got

    got = run(scenario)
    assert isinstance(got, SessionFailure) and got.kind == "input_required"


@pytest.mark.parametrize("flag", ["--form-as-list", "--form-state-number"])
def test_asking_for_a_form_it_cannot_read_is_a_bad_reply(
    tmp_path: Path, flag: str
) -> None:
    served = serving(tmp_path, "--form", flag)

    async def scenario() -> dict[str, Any] | InputAsked | SessionFailure:
        session = await served.opened(capabilities=FORMS)
        got = await session.ask_tool("echo", {}, 5)
        await session.close()
        return got

    got = run(scenario)
    assert isinstance(got, SessionFailure) and got.kind == "bad_reply"


def test_an_answer_repeats_the_call_with_its_state_as_it_came(tmp_path: Path) -> None:
    served = serving(tmp_path, "--form")

    async def scenario() -> str:
        session = await served.opened(capabilities=FORMS)
        asked = await session.ask_tool("echo", {"a": 1}, 5)
        assert isinstance(asked, InputAsked), asked
        got = text_of(await session.answer_tool("echo", {"a": 1}, asked, ANSWER, 5))
        await session.close()
        return got

    assert run(scenario) == '{"a": 1}'
    first, answered = _calls(served)
    assert answered["id"] != first["id"]
    assert answered["params"] == {
        "name": "echo",
        "arguments": {"a": 1},
        "inputResponses": ANSWER,
        "requestState": "made-up-state-1",
        "_meta": first["params"]["_meta"],
    }


def test_an_answer_to_a_form_with_no_state_sends_none(tmp_path: Path) -> None:
    served = serving(tmp_path, "--form", "--form-without-state")

    async def scenario() -> str:
        session = await served.opened(capabilities=FORMS)
        asked = await session.ask_tool("echo", {}, 5)
        assert isinstance(asked, InputAsked), asked
        assert asked.state is None
        got = text_of(await session.answer_tool("echo", {}, asked, ANSWER, 5))
        await session.close()
        return got

    assert run(scenario) == "{}"
    assert "requestState" not in _calls(served)[1]["params"]


def test_a_server_that_asks_again_after_the_answer_is_not_answered_twice(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path, "--form", "--form-again")

    async def scenario() -> dict[str, Any] | SessionFailure:
        session = await served.opened(capabilities=FORMS)
        asked = await session.ask_tool("echo", {}, 5)
        assert isinstance(asked, InputAsked), asked
        got = await session.answer_tool("echo", {}, asked, ANSWER, 5)
        await session.close()
        return got

    got = run(scenario)
    assert isinstance(got, SessionFailure) and got.kind == "input_required"
    assert len(_calls(served)) == 2


def test_an_answer_the_server_does_not_reply_to_times_out(tmp_path: Path) -> None:
    served = serving(tmp_path, "--form")

    async def scenario() -> dict[str, Any] | SessionFailure:
        session = await served.opened(capabilities=FORMS)
        asked = await session.ask_tool("slow", {}, 5)
        assert isinstance(asked, InputAsked), asked
        got = await session.answer_tool("slow", {}, asked, ANSWER, 0.3)
        await session.close()
        return got

    got = run(scenario)
    assert isinstance(got, SessionFailure) and got.kind == "timed_out"


def _link(served: Served, tmp_path: Path, confirm: ConfirmRule | None) -> ServerLink:
    async def started_transport(token: object) -> StdioTransport:
        made = await StdioTransport.start(served.argv, {}, str(tmp_path))
        assert isinstance(made, StdioTransport), made
        return made

    return ServerLink("notes", {}, started_transport, FakeClock(), print, "0", confirm)


def test_a_link_whose_file_may_be_asked_offers_forms_on_its_listing_too(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path)
    link = _link(served, tmp_path, RULE)

    async def scenario() -> None:
        await link.list_live(None, 5)
        assert isinstance(await link.ready(None, 5), McpSession)
        await link.close()

    run(scenario)
    sent = _capabilities_sent(served)
    assert sent["server/discover"] == [FORMS, FORMS]
    assert sent["tools/list"] == [FORMS] * 6


def test_a_link_whose_file_may_not_be_asked_offers_nothing(tmp_path: Path) -> None:
    served = serving(tmp_path)
    link = _link(served, tmp_path, None)

    async def scenario() -> None:
        await link.list_live(None, 5)
        assert isinstance(await link.ready(None, 5), McpSession)
        await link.close()

    run(scenario)
    sent = _capabilities_sent(served)
    assert sent["server/discover"] == [{}, {}]
    assert sent["tools/list"] == [{}] * 6
