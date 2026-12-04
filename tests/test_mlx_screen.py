"""The screen adapter sends only to its own base and adapter's server, in one shape."""

import asyncio

import httpx

from lamplighter.adapters.mlx_screen.owner import WantedServer, matches
from lamplighter.core.screen_text import screen_prompt
from lamplighter.ports import Failure, WindowScore
from tests.made_up_screen_server import (
    ADAPTER,
    HOME,
    OTHER_ADAPTER,
    PROGRAM,
    SERVER_DIR,
    WEIGHTS,
    MadeUpServer,
    screen_on,
    server_line,
)

WANTED = WantedServer(
    server_dir=SERVER_DIR,
    base=f"{HOME}/bases/{WEIGHTS}",
    adapter=f"{HOME}/adapters/{ADAPTER}/adapter",
)
STRANGER = "/usr/bin/nc -l 127.0.0.1 9941"
PROMPTS = (screen_prompt("A made-up window."), screen_prompt("Another one."))


def test_the_right_command_line_matches() -> None:
    assert matches(server_line(), WANTED)


def test_a_program_outside_the_server_folder_does_not_match() -> None:
    moved = server_line().replace(PROGRAM, "/opt/elsewhere/bin/python", 1)
    assert not matches(moved, WANTED)
    climbing = server_line().replace(PROGRAM, f"{SERVER_DIR}/../env2/python", 1)
    assert not matches(climbing, WANTED)


def test_another_base_or_another_adapter_does_not_match() -> None:
    assert not matches(server_line(weights="4" * 64), WANTED)
    assert not matches(server_line(adapter=OTHER_ADAPTER), WANTED)


def test_an_adapter_where_none_is_wanted_does_not_match() -> None:
    base_alone = WantedServer(SERVER_DIR, WANTED.base, None)
    assert matches(server_line(adapter=None), base_alone)
    assert not matches(server_line(), base_alone)
    assert not matches(server_line(adapter=None), WANTED)


def test_a_flag_given_twice_or_left_empty_does_not_match() -> None:
    twice = f"{server_line()} --adapter-path {HOME}/adapters/{ADAPTER}/adapter"
    assert not matches(twice, WANTED)
    base_alone = WantedServer(SERVER_DIR, WANTED.base, None)
    assert not matches(f"{server_line(adapter=None)} --adapter-path", base_alone)


def test_each_request_holds_exactly_five_keys_and_no_model() -> None:
    server = MadeUpServer(owners={9942: server_line()})
    found = asyncio.run(screen_on(server).score(PROMPTS, 20_000))
    assert isinstance(found, tuple)
    assert [port for port, _ in server.sent] == [9942, 9942]
    for _, body in server.sent:
        assert body == {
            "prompt": body["prompt"],
            "max_tokens": 1,
            "temperature": 0,
            "logprobs": True,
            "top_logprobs": 10,
        }
    assert [body["prompt"] for _, body in server.sent] == list(PROMPTS)


def test_a_stranger_on_a_screen_port_is_sent_nothing() -> None:
    server = MadeUpServer(owners={9941: STRANGER, 9943: server_line()})
    found = asyncio.run(screen_on(server).score(PROMPTS, 20_000))
    assert isinstance(found, tuple)
    assert {port for port, _ in server.sent} == {9943}


def test_a_server_for_another_adapter_is_sent_nothing() -> None:
    server = MadeUpServer(owners={9942: server_line(adapter=OTHER_ADAPTER)})
    found = asyncio.run(screen_on(server).score(PROMPTS, 20_000))
    assert isinstance(found, Failure)
    assert found.detail["reason"] == "no_server_for_adapter"
    assert server.sent == []


def test_a_deadline_that_passes_in_the_last_owner_check_is_named_as_such() -> None:
    server = MadeUpServer(owners={9941: server_line()}, owner_delay=0.5)
    found = asyncio.run(screen_on(server, ports=(9941,)).score(PROMPTS, 200))
    assert isinstance(found, Failure)
    assert found.detail["reason"] == "deadline"
    assert server.sent == []


def test_the_port_that_matched_last_is_looked_at_first() -> None:
    server = MadeUpServer(owners={9944: server_line()})
    screen = screen_on(server)
    asyncio.run(screen.score(PROMPTS[:1], 20_000))
    assert server.checked == [9941, 9942, 9943, 9944]
    server.checked.clear()
    asyncio.run(screen.score(PROMPTS[:1], 20_000))
    assert server.checked == [9944]


def test_a_failed_answer_is_that_prompt_s_alone() -> None:
    server = MadeUpServer(owners={9941: server_line()}, status=500)
    found = asyncio.run(screen_on(server).score(PROMPTS, 20_000))
    assert isinstance(found, tuple)
    assert all(
        isinstance(answer, Failure) and answer.detail["reason"] == "status"
        for answer in found
    )


def test_no_more_than_the_concurrency_is_sent_at_once() -> None:
    server = MadeUpServer(owners={9941: server_line()})
    open_now = [0]
    most = [0]
    answer = server.handle

    async def counted(request: httpx.Request) -> httpx.Response:
        open_now[0] += 1
        most[0] = max(most[0], open_now[0])
        await asyncio.sleep(0.005)
        try:
            return await answer(request)
        finally:
            open_now[0] -= 1

    server.handle = counted  # type: ignore[method-assign]
    many = tuple(screen_prompt(f"Window {n}.") for n in range(9))
    found = asyncio.run(screen_on(server, concurrency=2).score(many, 20_000))
    assert isinstance(found, tuple)
    assert all(isinstance(answer, WindowScore) for answer in found)
    assert most[0] == 2


def test_health_is_fatal_for_a_stranger_on_a_screen_port() -> None:
    server = MadeUpServer(owners={9941: STRANGER, 9942: server_line()})
    found = asyncio.run(screen_on(server).health())
    assert isinstance(found, Failure) and found.kind == "fatal"


def test_health_is_ok_beside_a_server_for_another_adapter() -> None:
    server = MadeUpServer(
        owners={9942: server_line(adapter=OTHER_ADAPTER), 9943: server_line()}
    )
    assert asyncio.run(screen_on(server).health()) is None


def test_health_is_unavailable_with_no_server_for_the_adapter() -> None:
    server = MadeUpServer(owners={9942: server_line(adapter=OTHER_ADAPTER)})
    found = asyncio.run(screen_on(server).health())
    assert isinstance(found, Failure) and found.kind == "unavailable"


def test_health_is_unavailable_when_the_server_does_not_answer_200() -> None:
    server = MadeUpServer(owners={9941: server_line()}, status=503)
    found = asyncio.run(screen_on(server).health())
    assert isinstance(found, Failure) and found.kind == "unavailable"
