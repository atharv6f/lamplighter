"""Whether a page's address was given to a run before its model wrote it."""

import json

import pytest

from lamplighter.core.page_given import page_given
from lamplighter.ports import BlobHandle, Event, JsonObject, output_id, to_plain

PAGE = "https://shop.example/offers?week=2"


def event(seq: int, kind: str, cause: str | None = None, **payload: object) -> Event:
    return Event(
        event_id=f"e{seq}",
        session_id="s1",
        seq=seq,
        pos=seq,
        run_id="r1",
        step=None,
        duration_ms=None,
        type=kind,
        v=1,
        at="2026-12-31T08:00:00Z",
        cause=cause,
        payload=payload,  # pyright: ignore[reportArgumentType]
    )


def read(
    seq: int, name: str, text: str, target: str = "", **more: object
) -> list[Event]:
    """A call of the tool `name` and its result, wrapped as outside text is."""
    wrapped = json.dumps({"from": name, "outside_text": text})
    return [
        event(seq, "tool_intent", name=name, target=target),
        event(seq + 1, "tool_result", cause=f"e{seq}", text=wrapped, **more),
    ]


def wrote(seq: int, text: str) -> Event:
    part: JsonObject = {"name": "web_search", "arguments": {"query": text}}
    return event(seq, "model_response", message={"parts": [part]})


def brief(text: str) -> Event:
    return event(1, "user_message", text=text, job_id="post-room", outside=False)


@pytest.mark.parametrize(
    "text",
    [
        f"Read {PAGE}.",
        f"See <a href='{PAGE}'>offers</a>",
        f"({PAGE}#today)",
        f'{{"link": "{PAGE}"}}',
        "https:\\/\\/shop.example\\/offers?week=2",
    ],
)
@pytest.mark.parametrize("tool", ["gmail__get_message", "web_search", "web_fetch"])
def test_an_address_that_mail_or_the_web_gave_was_given(text: str, tool: str) -> None:
    assert page_given(PAGE, [brief("Look."), *read(2, tool, text)])


def test_an_address_in_a_page_s_code_is_read_as_a_browser_reads_it() -> None:
    link = "https://shop.example/a?b=1&amp;c=2"
    given = read(2, "gmail__get_message", f'<a href="{link}">')
    assert page_given("https://shop.example/a?b=1&c=2", given)


def test_what_the_job_was_told_and_what_you_typed_count() -> None:
    assert page_given(PAGE, [brief(f"Read {PAGE} each day")])
    typed = event(1, "user_message", text=PAGE, outside=False, channel="app")
    assert page_given(PAGE, [typed])


def test_a_message_someone_else_wrote_does_not_count() -> None:
    forwarded = event(1, "user_message", text=PAGE, outside=True, channel="app")
    assert not page_given(PAGE, [forwarded])


@pytest.mark.parametrize(
    "asked",
    [
        "https://shop.example/offers?week=2&mail=mira",
        "https://shop.example/offers",
        "https://shop.example/offers?week=22",
        "https://elsewhere.example/offers?week=2",
        None,
    ],
)
def test_an_address_that_differs_at_all_was_not_given(asked: str | None) -> None:
    assert not page_given(asked, read(2, "gmail__get_message", PAGE))


def test_an_address_the_model_wrote_first_was_not_given_by_an_echo_of_it() -> None:
    echoed = [brief("Look."), wrote(2, f"what is {PAGE}"), *read(3, "web_search", PAGE)]
    assert not page_given(PAGE, echoed)
    encoded = "https%3A%2F%2Fshop.example%2Foffers%3Fweek%3D2"
    assert not page_given(PAGE, [wrote(2, encoded), *read(3, "web_search", PAGE)])


@pytest.mark.parametrize(
    "written",
    [
        "shop.example/offers?week=2",
        "https://shop.example/offers?week=\u200b2",
        "HTTPS://SHOP.EXAMPLE/OFFERS?WEEK=2",
        "shop.example/off\ners?\tweek=2",
        "h t t p s://shop . example/offers ? week = 2",
        "shop.example&#47;offers&#63;week&#61;2",
    ],
)
def test_one_it_wrote_with_other_marks_was_not_given_by_what_came_back(
    written: str,
) -> None:
    drafted = [wrote(2, written), *read(3, "gmail__get_message", PAGE)]
    assert not page_given(PAGE, drafted)


@pytest.mark.parametrize("tool", ["shell", "read_file", "search_files"])
def test_a_file_or_a_command_gives_no_address(tool: str) -> None:
    assert not page_given(PAGE, read(2, tool, PAGE))


def test_the_rest_of_a_long_mail_gives_one_and_the_rest_of_an_output_does_not() -> None:
    blob = BlobHandle("ab" * 32, 9, "text/plain")
    whole, output = to_plain(blob), output_id(blob)
    more = read(4, "read_output", PAGE, output)
    assert page_given(PAGE, [*read(2, "gmail__a", "cut", full_output=whole), *more])
    assert not page_given(PAGE, [*read(2, "shell", "cut", full_output=whole), *more])
