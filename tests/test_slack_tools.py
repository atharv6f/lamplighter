"""The name of a Slack channel or person, against a made-up Slack on httpx's mock."""

import asyncio
from typing import Any

import httpx
import pytest

from lamplighter.adapters.mcp_wire import SessionFailure
from lamplighter.adapters.slack_tools import CHANNEL_NAME, SlackTools

DANA = {"user": {"id": "U7", "name": "dana", "real_name": "Dana Reed"}}


def ran(
    place: str, **answers: dict[str, Any] | int | httpx.HTTPError
) -> tuple[dict[str, Any] | SessionFailure, list[str]]:
    """Ask what a place is called, and give the answer with each address asked."""
    asked: list[str] = []

    def slack(request: httpx.Request) -> httpx.Response:
        asked.append(f"{request.method} {request.url}")
        answer = answers[request.url.path.rsplit("/", 1)[1].replace(".", "_")]
        if isinstance(answer, httpx.HTTPError):
            raise answer
        if isinstance(answer, int):
            return httpx.Response(answer)
        return httpx.Response(200, json={"ok": True, **answer})

    async def scenario() -> dict[str, Any] | SessionFailure:
        async with httpx.AsyncClient(transport=httpx.MockTransport(slack)) as http:
            return await SlackTools().call(http, CHANNEL_NAME, {"channel_id": place})

    return asyncio.run(scenario()), asked


def named(place: str, **answers: dict[str, Any]) -> str:
    got, _ = ran(place, **answers)
    assert isinstance(got, dict), got
    return got["structuredContent"]["name"]


def failed(place: str, **answers: dict[str, Any] | int | httpx.HTTPError) -> str:
    got, _ = ran(place, **answers)
    assert isinstance(got, SessionFailure), got
    return got.kind


def test_a_channel_is_named_with_its_mark() -> None:
    got, asked = ran("C1", conversations_info={"channel": {"name": "launch"}})
    assert got == {
        "content": [{"type": "text", "text": "#launch"}],
        "structuredContent": {"name": "#launch"},
    }
    assert asked == ["GET https://slack.com/api/conversations.info?channel=C1"]


def test_a_chat_with_one_person_is_named_by_the_person() -> None:
    chat = {"channel": {"is_im": True, "user": "U7"}}
    assert named("D1", conversations_info=chat, users_info=DANA) == "Dana Reed (@dana)"


def test_a_chat_of_several_people_names_them() -> None:
    chat = {"channel": {"is_mpim": True, "name": "mpdm-dana--jo-ann--mira-1"}}
    assert named("G1", conversations_info=chat) == "@dana, @jo-ann, @mira"
    chat = {"channel": {"is_mpim": True, "name": "mpdm-a--b--c--d--e-1"}}
    assert named("G1", conversations_info=chat) == "@a, @b, @c and 2 more"


def test_a_message_to_a_person_s_own_id_names_the_person() -> None:
    assert named("U7", users_info=DANA) == "Dana Reed (@dana)"
    assert named("U7", users_info={"user": {"name": "dana"}}) == "@dana"


@pytest.mark.parametrize(
    ("answer", "kind"),
    [
        ({"ok": False, "error": "channel_not_found"}, "left_alone"),
        ({"ok": False, "error": "missing_scope"}, "left_alone"),
        ({"ok": False, "channel": {"name": "launch"}}, "left_alone"),
        ({"ok": False, "error": "token_expired"}, "sign_in_needed"),
        ({"channel": {"name": ""}}, "bad_reply"),
        ({"channel": {"is_im": True}}, "bad_reply"),
        ({"channel": "launch"}, "left_alone"),
        (500, "bad_reply"),
        (httpx.ConnectError("made up"), "unreachable"),
    ],
)
def test_an_answer_without_a_name_is_a_failure(
    answer: dict[str, Any] | int | httpx.HTTPError, kind: str
) -> None:
    assert failed("C1", conversations_info=answer) == kind


def test_a_person_without_a_handle_has_no_name() -> None:
    assert failed("U7", users_info={"user": {"real_name": "Dana Reed"}}) == "bad_reply"


def test_an_id_cannot_ask_for_something_else() -> None:
    _, [asked] = ran("C1&user=U7#", conversations_info={"channel": {"name": "launch"}})
    assert asked.endswith("?channel=C1%26user%3DU7%23")
